"""Unit tests for destroy's stop-on-failure, sign-out, deploy-key cleanup, and deploy's key reuse."""

import json
import sys
from unittest.mock import MagicMock, patch

import pytest
from dotenv import dotenv_values

import scripts.common.credentials as credentials
import scripts.common.destroy as destroy_mod

ROOTS = [
    "lab4-pubsec-fraud-agents",
    "lab3-agentic-fleet-management",
    "lab2-vector-search",
    "lab1-tool-calling",
    "core",
]


def _deployed(tmp_path, roots):
    for root in roots:
        (tmp_path / "terraform" / root).mkdir(parents=True)
        (tmp_path / "terraform" / root / "terraform.tfstate").write_text("{}")


def _run_destroy(tmp_path, destroyed, confirm="y", sign_out=False):
    creds_file = tmp_path / "credentials.env"
    with (
        patch.object(sys, "argv", ["destroy"]),
        patch.object(destroy_mod, "get_project_root", return_value=tmp_path),
        patch.object(destroy_mod, "ensure_confluent_login"),
        patch.object(
            destroy_mod,
            "load_or_create_credentials_file",
            return_value=(creds_file, dotenv_values(creds_file)),
        ),
        patch("builtins.input", return_value=confirm),
        patch.object(destroy_mod, "run_terraform_destroy", side_effect=destroyed) as tf,
        patch.object(destroy_mod, "_cleanup_mcp"),
        patch.object(destroy_mod, "delete_deploy_key") as delete_key,
        patch.object(destroy_mod, "prompt_yes_no", return_value=sign_out),
        patch.object(destroy_mod, "confluent_logout") as logout,
    ):
        destroy_mod.main()
    return tf, delete_key, logout


class TestDestroy:
    def test_stops_at_the_first_failed_root(self, tmp_path):
        """Destroying core after a failed lab would delete the environment under the lab's state."""
        _deployed(tmp_path, ["lab1-tool-calling", "core"])
        with pytest.raises(SystemExit) as exc:
            tf, _, _ = _run_destroy(tmp_path, destroyed=[False, True])
        assert exc.value.code == 1
        assert (tmp_path / "terraform" / "core" / "terraform.tfstate").exists()

    def test_never_asks_for_a_cloud_provider(self, tmp_path):
        prompts = []
        with (
            patch.object(sys, "argv", ["destroy"]),
            patch.object(destroy_mod, "get_project_root", return_value=tmp_path),
            patch.object(destroy_mod, "ensure_confluent_login"),
            patch(
                "builtins.input",
                side_effect=lambda text: prompts.append(text) or "n",
            ),
            pytest.raises(SystemExit),
        ):
            destroy_mod.main()
        assert prompts == ["\nAre you sure you want to proceed? (y/n): "]

    def test_yes_at_the_end_signs_out_and_deletes_credentials(self, tmp_path):
        (tmp_path / "credentials.env").write_text('TF_VAR_cloud_provider="aws"\n')
        _, delete_key, logout = _run_destroy(tmp_path, destroyed=[], sign_out=True)
        delete_key.assert_called_once()
        logout.assert_called_once()
        assert not (tmp_path / "credentials.env").exists()

    def test_no_at_the_end_keeps_credentials_and_the_login(self, tmp_path):
        (tmp_path / "credentials.env").write_text('TF_VAR_cloud_provider="aws"\n')
        _, _, logout = _run_destroy(tmp_path, destroyed=[], sign_out=False)
        logout.assert_not_called()
        assert (tmp_path / "credentials.env").exists()


class TestDeleteDeployKey:
    def _creds(self, tmp_path):
        creds_file = tmp_path / "credentials.env"
        creds_file.write_text(
            'TF_VAR_confluent_cloud_api_key="KEY1"\n'
            'TF_VAR_confluent_cloud_api_secret="SECRET1"\nKEEP="1"\n'
        )
        return creds_file

    def test_deletes_a_key_deploy_created(self, tmp_path):
        creds_file = self._creds(tmp_path)
        calls = []

        def iam(method, key, secret):
            calls.append(method)
            if method == "GET":
                return 200, {"spec": {"description": "streaming-agents deploy key"}}
            return 204, {}

        with patch.object(destroy_mod, "_iam_api_key", side_effect=iam):
            destroy_mod.delete_deploy_key(creds_file)
        assert calls == ["GET", "DELETE"]
        assert dotenv_values(creds_file) == {"KEEP": "1"}

    def test_keeps_a_key_the_user_typed_in(self, tmp_path):
        creds_file = self._creds(tmp_path)
        with patch.object(
            destroy_mod,
            "_iam_api_key",
            return_value=(200, {"spec": {"description": "my own key"}}),
        ) as iam:
            destroy_mod.delete_deploy_key(creds_file)
        assert [c.args[0] for c in iam.call_args_list] == ["GET"]
        assert dotenv_values(creds_file)["TF_VAR_confluent_cloud_api_key"] == "KEY1"


class TestCloudApiKey:
    SAVED = {
        "TF_VAR_confluent_cloud_api_key": "KEY1",
        "TF_VAR_confluent_cloud_api_secret": "SECRET1",
    }

    def test_reuses_a_saved_key_the_account_can_see(self):
        with (
            patch.object(credentials, "key_in_signed_in_account", return_value=True),
            patch.object(credentials, "generate_confluent_api_keys") as create,
        ):
            assert credentials.cloud_api_key(dict(self.SAVED)) == ("KEY1", "SECRET1")
        create.assert_not_called()

    def test_replaces_a_key_from_another_account(self):
        with (
            patch.object(credentials, "key_in_signed_in_account", return_value=False),
            patch.object(
                credentials, "generate_confluent_api_keys", return_value=("K2", "S2")
            ),
        ):
            assert credentials.cloud_api_key(dict(self.SAVED)) == ("K2", "S2")

    def test_new_key_is_user_owned_and_marked_as_a_deploy_key(self):
        result = MagicMock(
            returncode=0,
            stdout=json.dumps({"api_key": "K", "api_secret": "S"}),
            stderr="",
        )
        with patch.object(credentials.subprocess, "run", return_value=result) as run:
            assert credentials.generate_confluent_api_keys() == ("K", "S")
        argv = run.call_args.args[0]
        assert "--service-account" not in argv
        assert argv[argv.index("--description") + 1] == "streaming-agents deploy key"
        assert run.call_count == 1  # no service account, no role binding
