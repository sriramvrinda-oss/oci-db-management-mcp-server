"""OCI authentication and config helpers."""
import os
import oci


def get_config(config_file: str = "~/.oci/config", profile: str = "DEFAULT") -> dict:
    """Load and validate OCI config from file or environment variables."""
    config_file = os.path.expanduser(config_file)

    # Support env-var override for containerized/CI use
    env_config = {
        "user": os.environ.get("OCI_USER"),
        "tenancy": os.environ.get("OCI_TENANCY"),
        "fingerprint": os.environ.get("OCI_FINGERPRINT"),
        "key_file": os.environ.get("OCI_KEY_FILE"),
        "region": os.environ.get("OCI_REGION"),
    }

    if all(env_config.values()):
        return env_config

    config = oci.config.from_file(config_file, profile)
    oci.config.validate_config(config)
    return config


def get_db_management_client(config: dict) -> oci.database_management.DbManagementClient:
    return oci.database_management.DbManagementClient(config)


def get_diagnosability_client(config: dict) -> oci.database_management.DiagnosabilityClient:
    return oci.database_management.DiagnosabilityClient(config)


def get_sql_tuning_client(config: dict) -> oci.database_management.SqlTuningClient:
    return oci.database_management.SqlTuningClient(config)


def get_perfhub_client(config: dict) -> oci.database_management.PerfhubClient:
    return oci.database_management.PerfhubClient(config)


def get_mysql_client(config: dict) -> oci.database_management.ManagedMySqlDatabasesClient:
    return oci.database_management.ManagedMySqlDatabasesClient(config)


def get_identity_client(config: dict) -> oci.identity.IdentityClient:
    return oci.identity.IdentityClient(config)


def get_object_storage_client(config: dict) -> oci.object_storage.ObjectStorageClient:
    return oci.object_storage.ObjectStorageClient(config)
