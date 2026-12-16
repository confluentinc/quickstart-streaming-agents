"""
Quickstart Streaming Agents - Modern Python Tooling

Cross-platform tools for managing Confluent streaming agents workflows:
- Document publishing to Kafka topics
- Query publishing for Flink SQL
- Lab data generation from pre-captured datasets

All tools support both UV and traditional Python environments with
automatic cloud provider detection and robust error handling.
"""

__version__ = "0.2.0"
__author__ = "Confluent"


def _trust_os_certificates() -> None:
    """Verify HTTPS with the operating system's certificate store (macOS Keychain, Windows store), not certifi's.

    Corporate laptops behind a TLS-inspecting proxy (Zscaler and the like) trust the company's root
    certificate only in the OS store, so Python's own list fails with CERTIFICATE_VERIFY_FAILED while
    the browser, Confluent CLI and Terraform work. Every entry point imports this package first.
    """
    try:
        import truststore

        truststore.inject_into_ssl()
    except (
        Exception
    ):  # a missing or broken OS store must not stop the tools; certifi still works
        pass


_trust_os_certificates()
