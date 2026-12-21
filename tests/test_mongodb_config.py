import importlib
import io
import os
import unittest
from contextlib import redirect_stdout
from unittest.mock import MagicMock, patch

from pymongo.errors import OperationFailure

import daily_sync
import search_engine
from brain import cve_bridge


class MongoDBConfigurationTests(unittest.TestCase):
    def setUp(self):
        # Test-only URI. Never use real credentials in regression tests.
        self.mongo_uri = (
            "mongodb+srv://test-user:test-password@"
            "cluster.example.test/?retryWrites=true&w=majority"
        )

    @staticmethod
    def make_mock_client():
        client = MagicMock(name="mongo_client")
        database = MagicMock(name="threat_intel_database")
        collection = MagicMock(name="vulnerabilities_collection")

        client.__getitem__.return_value = database
        database.__getitem__.return_value = collection

        return client, database, collection

    def assert_collection_path(self, client, database):
        client.__getitem__.assert_called_once_with("threat_intel")
        database.__getitem__.assert_called_once_with("vulnerabilities")

    # ---------------------------------------------------------
    # MongoDB configuration
    # ---------------------------------------------------------

    def test_search_engine_rejects_missing_mongo_uri(self):
        with (
            patch.object(search_engine, "MONGO_URI", None),
            patch.object(search_engine, "MongoClient") as mongo_client,
        ):
            with self.assertRaisesRegex(RuntimeError, "MONGO_URI"):
                search_engine.connect_db()

        mongo_client.assert_not_called()

    def test_daily_sync_rejects_missing_mongo_uri(self):
        with (
            patch.object(daily_sync, "MONGO_URI", None),
            patch.object(daily_sync, "MongoClient") as mongo_client,
        ):
            with self.assertRaisesRegex(RuntimeError, "MONGO_URI"):
                daily_sync.setup_database()

        mongo_client.assert_not_called()

    def test_cve_bridge_handles_missing_mongo_uri(self):
        with (
            patch.object(cve_bridge, "MONGO_URI", None),
            patch.object(cve_bridge, "MongoClient") as mongo_client,
            redirect_stdout(io.StringIO()),
        ):
            result = cve_bridge.search_nvd_database("Log4j")

        self.assertEqual(result, "Database configuration error.")
        mongo_client.assert_not_called()

    # ---------------------------------------------------------
    # Database and collection consistency
    # ---------------------------------------------------------

    def test_search_engine_uses_expected_database_and_collection(self):
        client, database, collection = self.make_mock_client()

        with (
            patch.object(search_engine, "MONGO_URI", self.mongo_uri),
            patch.object(
                search_engine, "MongoClient", return_value=client
            ) as mongo_client,
            patch.object(
                search_engine.certifi, "where", return_value="/test/ca.pem"
            ),
        ):
            result = search_engine.connect_db()

        self.assertIs(result, collection)
        self.assert_collection_path(client, database)
        client.admin.command.assert_called_once_with("ping")

        mongo_client.assert_called_once_with(
            self.mongo_uri,
            tlsCAFile="/test/ca.pem",
            serverSelectionTimeoutMS=5000,
        )

        # The returned collection still needs its live client.
        client.close.assert_not_called()

    def test_daily_sync_uses_expected_database_and_collection(self):
        client, database, collection = self.make_mock_client()

        with (
            patch.object(daily_sync, "MONGO_URI", self.mongo_uri),
            patch.object(
                daily_sync, "MongoClient", return_value=client
            ) as mongo_client,
            patch.object(
                daily_sync.certifi, "where", return_value="/test/ca.pem"
            ),
        ):
            result = daily_sync.setup_database()

        self.assertIs(result, collection)
        self.assert_collection_path(client, database)
        client.admin.command.assert_called_once_with("ping")

        mongo_client.assert_called_once_with(
            self.mongo_uri,
            tlsCAFile="/test/ca.pem",
            serverSelectionTimeoutMS=5000,
        )

        client.close.assert_not_called()

    def test_cve_bridge_uses_expected_database_and_collection(self):
        client, database, collection = self.make_mock_client()
        collection.find.return_value.sort.return_value.limit.return_value = []

        with (
            patch.object(cve_bridge, "MONGO_URI", self.mongo_uri),
            patch.object(
                cve_bridge, "MongoClient", return_value=client
            ),
            redirect_stdout(io.StringIO()),
        ):
            result = cve_bridge.search_nvd_database("Log4j")

        self.assertTrue(result.startswith("I found no vulnerabilities"))
        self.assert_collection_path(client, database)
        client.close.assert_called_once_with()

    # ---------------------------------------------------------
    # MongoDB authentication failures
    # ---------------------------------------------------------

    def test_search_engine_closes_client_when_authentication_fails(self):
        client, _, _ = self.make_mock_client()
        client.admin.command.side_effect = OperationFailure(
            "authentication failed", code=8000
        )

        with (
            patch.object(search_engine, "MONGO_URI", self.mongo_uri),
            patch.object(search_engine, "MongoClient", return_value=client),
        ):
            with self.assertRaises(OperationFailure):
                search_engine.connect_db()

        client.close.assert_called_once_with()

    def test_daily_sync_closes_client_when_authentication_fails(self):
        client, _, _ = self.make_mock_client()
        client.admin.command.side_effect = OperationFailure(
            "authentication failed", code=8000
        )

        with (
            patch.object(daily_sync, "MONGO_URI", self.mongo_uri),
            patch.object(daily_sync, "MongoClient", return_value=client),
        ):
            with self.assertRaises(OperationFailure):
                daily_sync.setup_database()

        client.close.assert_called_once_with()

    def test_cve_bridge_handles_authentication_failure_and_closes_client(self):
        client, _, collection = self.make_mock_client()
        collection.find.side_effect = OperationFailure(
            "authentication failed", code=8000
        )

        with (
            patch.object(cve_bridge, "MONGO_URI", self.mongo_uri),
            patch.object(
                cve_bridge, "MongoClient", return_value=client
            ),
            redirect_stdout(io.StringIO()),
        ):
            result = cve_bridge.search_nvd_database("Log4j")

        self.assertEqual(
            result,
            "I am unable to connect to the Atlas cloud database.",
        )
        client.close.assert_called_once_with()

    # ---------------------------------------------------------
    # Optional NVD API key
    # ---------------------------------------------------------

    def assert_nvd_header_configuration(self, api_key, expected_headers):
        original_key = daily_sync.NVD_API_KEY
        original_headers = daily_sync.HEADERS

        try:
            with (
                patch.dict(os.environ, {"NVD_API_KEY": api_key}),
                patch.object(daily_sync.requests, "get") as mocked_get,
                patch.object(daily_sync.time, "sleep"),
                redirect_stdout(io.StringIO()),
            ):
                mocked_get.return_value.status_code = 200
                mocked_get.return_value.json.return_value = {
                    "totalResults": 0,
                    "vulnerabilities": [],
                }

                # Re-evaluate module-level configuration from the
                # controlled test environment.
                importlib.reload(daily_sync)

                daily_sync.fetch_recent_cves(MagicMock())

                self.assertEqual(daily_sync.HEADERS, expected_headers)
                self.assertEqual(
                    mocked_get.call_args.kwargs["headers"],
                    expected_headers,
                )
        finally:
            # Do not leave reloaded test configuration in other tests.
            daily_sync.NVD_API_KEY = original_key
            daily_sync.HEADERS = original_headers

    def test_nvd_api_key_is_optional(self):
        self.assert_nvd_header_configuration("", {})

    def test_nvd_api_key_is_sent_when_configured(self):
        self.assert_nvd_header_configuration(
            "test-only-nvd-key",
            {"apiKey": "test-only-nvd-key"},
        )


if __name__ == "__main__":
    unittest.main()
