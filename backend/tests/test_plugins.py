import unittest

from dorwy.notifications.service import list_notifications
from dorwy.plugins import service as plugins
from dorwy.plugins.manifest import validate_manifest
from tests.helpers import temp_library


def make_manifest(**overrides) -> dict:
    manifest = {
        "id": "com.example.letterboxd-import",
        "name": "Letterboxd Import",
        "version": "1.0.0",
        "description": "Imports a Letterboxd diary export as ratings and watch history.",
        "author": "Example Author",
        "sdk_version": "1.0",
        "capabilities": ["importer", "command_palette_command"],
        "permissions": ["import_data", "register_commands"],
        "subscribes_to": ["media_imported"],
    }
    manifest.update(overrides)
    return manifest


class ManifestValidationTests(unittest.TestCase):
    def test_valid_manifest_has_no_errors(self):
        self.assertEqual(validate_manifest(make_manifest()), [])

    def test_missing_required_field_is_reported(self):
        manifest = make_manifest()
        del manifest["sdk_version"]
        errors = validate_manifest(manifest)
        self.assertTrue(any("sdk_version" in e for e in errors))

    def test_bad_id_format_is_rejected(self):
        errors = validate_manifest(make_manifest(id="Not A Valid Id!"))
        self.assertTrue(any("id" in e.lower() for e in errors))

    def test_unknown_capability_is_rejected(self):
        errors = validate_manifest(make_manifest(capabilities=["mind_control"]))
        self.assertTrue(any("mind_control" in e for e in errors))

    def test_unknown_permission_is_rejected(self):
        errors = validate_manifest(make_manifest(permissions=["delete_everything"]))
        self.assertTrue(any("delete_everything" in e for e in errors))

    def test_unsupported_sdk_version_is_rejected(self):
        errors = validate_manifest(make_manifest(sdk_version="99.0"))
        self.assertTrue(any("sdk_version" in e for e in errors))

    def test_entry_point_is_optional(self):
        self.assertEqual(validate_manifest(make_manifest()), [])  # no entry_point key at all

    def test_plain_filename_entry_point_is_accepted(self):
        self.assertEqual(validate_manifest(make_manifest(entry_point="main.py")), [])

    def test_entry_point_with_a_path_separator_is_rejected(self):
        for bad in ("sub/main.py", "../main.py", "/etc/passwd", "a\\b.py"):
            errors = validate_manifest(make_manifest(entry_point=bad))
            self.assertTrue(errors, f"expected {bad!r} to be rejected")

    def test_entry_point_starting_with_a_dot_is_rejected(self):
        errors = validate_manifest(make_manifest(entry_point="..hidden"))
        self.assertTrue(errors)


class LifecycleTests(unittest.TestCase):
    def setUp(self) -> None:
        self.conn, self.db_path, self._tmp = temp_library()

    def tearDown(self) -> None:
        self.conn.close()
        self._tmp.cleanup()

    def test_install_rejects_invalid_manifest(self):
        with self.assertRaises(ValueError):
            plugins.install_plugin(self.conn, {"id": "x"})

    def test_install_then_get_round_trips(self):
        plugin = plugins.install_plugin(self.conn, make_manifest())
        self.assertEqual(plugin["state"], "installed")
        self.assertEqual(plugin["permissions_granted"], [])
        self.assertEqual(sorted(plugin["capabilities"]), ["command_palette_command", "importer"])
        fetched = plugins.get_plugin(self.conn, "com.example.letterboxd-import")
        self.assertEqual(fetched["name"], "Letterboxd Import")

    def test_install_twice_rejected(self):
        plugins.install_plugin(self.conn, make_manifest())
        with self.assertRaises(ValueError):
            plugins.install_plugin(self.conn, make_manifest())

    def test_entry_point_is_stored_and_survives_update(self):
        plugin = plugins.install_plugin(self.conn, make_manifest(entry_point="main.py"))
        self.assertEqual(plugin["entry_point"], "main.py")
        updated = plugins.update_plugin(
            self.conn, plugin["id"], make_manifest(entry_point="run.py", version="1.1.0")
        )
        self.assertEqual(updated["entry_point"], "run.py")

    def test_entry_point_defaults_to_none_when_not_declared(self):
        plugin = plugins.install_plugin(self.conn, make_manifest())
        self.assertIsNone(plugin["entry_point"])

    def test_install_records_event_subscription(self):
        plugins.install_plugin(self.conn, make_manifest())
        self.assertEqual(
            plugins.list_event_subscriptions(self.conn, "com.example.letterboxd-import"),
            ["media_imported"],
        )

    def test_enable_requires_all_requested_permissions_granted(self):
        plugins.install_plugin(self.conn, make_manifest())
        with self.assertRaises(ValueError):
            plugins.enable_plugin(self.conn, "com.example.letterboxd-import")
        plugins.grant_permission(self.conn, "com.example.letterboxd-import", "import_data")
        with self.assertRaises(ValueError):
            plugins.enable_plugin(self.conn, "com.example.letterboxd-import")
        plugins.grant_permission(self.conn, "com.example.letterboxd-import", "register_commands")
        plugin = plugins.enable_plugin(self.conn, "com.example.letterboxd-import")
        self.assertEqual(plugin["state"], "enabled")

    def test_grant_unrequested_permission_rejected(self):
        plugins.install_plugin(self.conn, make_manifest())
        with self.assertRaises(ValueError):
            plugins.grant_permission(self.conn, "com.example.letterboxd-import", "read_database")

    def test_disable_then_list_by_state(self):
        plugins.install_plugin(self.conn, make_manifest())
        plugins.grant_permission(self.conn, "com.example.letterboxd-import", "import_data")
        plugins.grant_permission(self.conn, "com.example.letterboxd-import", "register_commands")
        plugins.enable_plugin(self.conn, "com.example.letterboxd-import")
        plugins.disable_plugin(self.conn, "com.example.letterboxd-import", reason="testing")
        self.assertEqual(len(plugins.list_plugins(self.conn, state="disabled")), 1)
        self.assertEqual(len(plugins.list_plugins(self.conn, state="enabled")), 0)

    def test_revoke_permission_disables_enabled_plugin(self):
        plugins.install_plugin(self.conn, make_manifest())
        plugins.grant_permission(self.conn, "com.example.letterboxd-import", "import_data")
        plugins.grant_permission(self.conn, "com.example.letterboxd-import", "register_commands")
        plugins.enable_plugin(self.conn, "com.example.letterboxd-import")
        plugin = plugins.revoke_permission(self.conn, "com.example.letterboxd-import", "import_data")
        self.assertEqual(plugin["state"], "disabled")
        self.assertIn("import_data", plugin["disabled_reason"])

    def test_reload_requires_enabled(self):
        plugins.install_plugin(self.conn, make_manifest())
        with self.assertRaises(ValueError):
            plugins.reload_plugin(self.conn, "com.example.letterboxd-import")
        plugins.grant_permission(self.conn, "com.example.letterboxd-import", "import_data")
        plugins.grant_permission(self.conn, "com.example.letterboxd-import", "register_commands")
        plugins.enable_plugin(self.conn, "com.example.letterboxd-import")
        plugin = plugins.reload_plugin(self.conn, "com.example.letterboxd-import")
        self.assertIsNotNone(plugin["last_reloaded_at"])

    def test_update_keeps_still_requested_permissions_and_drops_others(self):
        plugins.install_plugin(self.conn, make_manifest())
        plugins.grant_permission(self.conn, "com.example.letterboxd-import", "import_data")
        plugins.grant_permission(self.conn, "com.example.letterboxd-import", "register_commands")
        plugins.enable_plugin(self.conn, "com.example.letterboxd-import")

        updated = plugins.update_plugin(
            self.conn,
            "com.example.letterboxd-import",
            make_manifest(version="2.0.0", permissions=["import_data", "read_database"]),
        )
        # import_data survives (still requested + was granted); register_commands
        # is gone from the request so it's dropped; read_database is newly
        # requested but never granted -> plugin drops to disabled.
        self.assertEqual(updated["permissions_granted"], ["import_data"])
        self.assertEqual(updated["state"], "disabled")
        self.assertIn("read_database", updated["disabled_reason"])

    def test_update_cannot_change_id(self):
        plugins.install_plugin(self.conn, make_manifest())
        with self.assertRaises(ValueError):
            plugins.update_plugin(
                self.conn, "com.example.letterboxd-import", make_manifest(id="com.example.other")
            )

    def test_remove_keeps_plugin_data_by_default(self):
        plugins.install_plugin(self.conn, make_manifest())
        plugins.set_plugin_data(self.conn, "com.example.letterboxd-import", "last_import_path", "/tmp/diary.csv")
        plugins.remove_plugin(self.conn, "com.example.letterboxd-import")
        self.assertIsNone(plugins.get_plugin(self.conn, "com.example.letterboxd-import"))
        self.assertEqual(
            plugins.get_plugin_data(self.conn, "com.example.letterboxd-import", "last_import_path"),
            "/tmp/diary.csv",
        )

    def test_remove_with_keep_data_false_purges_data(self):
        plugins.install_plugin(self.conn, make_manifest())
        plugins.set_plugin_data(self.conn, "com.example.letterboxd-import", "k", "v")
        plugins.remove_plugin(self.conn, "com.example.letterboxd-import", keep_data=False)
        self.assertIsNone(plugins.get_plugin_data(self.conn, "com.example.letterboxd-import", "k"))

    def test_plugin_data_reattaches_on_reinstall(self):
        plugins.install_plugin(self.conn, make_manifest())
        plugins.set_plugin_data(self.conn, "com.example.letterboxd-import", "k", "v1")
        plugins.remove_plugin(self.conn, "com.example.letterboxd-import")
        plugins.install_plugin(self.conn, make_manifest())
        self.assertEqual(plugins.get_plugin_data(self.conn, "com.example.letterboxd-import", "k"), "v1")


class CapabilityTests(unittest.TestCase):
    def setUp(self) -> None:
        self.conn, self.db_path, self._tmp = temp_library()
        plugins.install_plugin(self.conn, make_manifest())

    def tearDown(self) -> None:
        self.conn.close()
        self._tmp.cleanup()

    def _enable(self):
        plugins.grant_permission(self.conn, "com.example.letterboxd-import", "import_data")
        plugins.grant_permission(self.conn, "com.example.letterboxd-import", "register_commands")
        plugins.enable_plugin(self.conn, "com.example.letterboxd-import")

    def test_register_capability_requires_enabled(self):
        with self.assertRaises(ValueError):
            plugins.register_capability(
                self.conn, "com.example.letterboxd-import", "command_palette_command", "import_diary"
            )

    def test_register_capability_requires_declared_type(self):
        self._enable()
        with self.assertRaises(ValueError):
            plugins.register_capability(
                self.conn, "com.example.letterboxd-import", "theme", "midnight"
            )

    def test_register_capability_requires_matching_permission(self):
        self._enable()
        plugins.revoke_permission(self.conn, "com.example.letterboxd-import", "register_commands")
        with self.assertRaises(ValueError):
            plugins.register_capability(
                self.conn, "com.example.letterboxd-import", "command_palette_command", "import_diary"
            )

    def test_register_and_list_command_capability(self):
        self._enable()
        cap = plugins.register_capability(
            self.conn,
            "com.example.letterboxd-import",
            "command_palette_command",
            "import_diary",
            config={"label": "Import Letterboxd Diary..."},
        )
        self.assertEqual(cap["config"]["label"], "Import Letterboxd Diary...")
        commands = plugins.list_plugin_commands(self.conn)
        self.assertEqual(len(commands), 1)
        self.assertEqual(commands[0]["plugin_name"], "Letterboxd Import")

    def test_disabled_plugin_capabilities_disappear_from_enabled_only_query(self):
        self._enable()
        plugins.register_capability(
            self.conn, "com.example.letterboxd-import", "command_palette_command", "import_diary"
        )
        plugins.disable_plugin(self.conn, "com.example.letterboxd-import")
        self.assertEqual(plugins.list_capabilities(self.conn, enabled_only=True), [])
        self.assertEqual(len(plugins.list_capabilities(self.conn, enabled_only=False)), 1)

    def test_unregister_capability(self):
        self._enable()
        plugins.register_capability(
            self.conn, "com.example.letterboxd-import", "command_palette_command", "import_diary"
        )
        plugins.unregister_capability(
            self.conn, "com.example.letterboxd-import", "command_palette_command", "import_diary"
        )
        self.assertEqual(plugins.list_capabilities(self.conn), [])


class EventDispatchTests(unittest.TestCase):
    def setUp(self) -> None:
        self.conn, self.db_path, self._tmp = temp_library()
        plugins.install_plugin(self.conn, make_manifest())
        plugins.grant_permission(self.conn, "com.example.letterboxd-import", "import_data")
        plugins.grant_permission(self.conn, "com.example.letterboxd-import", "register_commands")
        plugins.enable_plugin(self.conn, "com.example.letterboxd-import")

    def tearDown(self) -> None:
        self.conn.close()
        self._tmp.cleanup()

    def test_dispatch_logs_for_subscribed_enabled_plugin(self):
        logged = plugins.dispatch_plugin_event(self.conn, "media_imported", {"media_id": 42})
        self.assertEqual(len(logged), 1)
        log = plugins.list_plugin_event_log(self.conn, "com.example.letterboxd-import")
        self.assertEqual(len(log), 1)
        self.assertEqual(log[0]["payload"]["media_id"], 42)

    def test_dispatch_ignores_unsubscribed_event(self):
        logged = plugins.dispatch_plugin_event(self.conn, "rating_changed", {})
        self.assertEqual(logged, [])

    def test_dispatch_ignores_disabled_plugin(self):
        plugins.disable_plugin(self.conn, "com.example.letterboxd-import")
        logged = plugins.dispatch_plugin_event(self.conn, "media_imported", {})
        self.assertEqual(logged, [])

    def test_subscribe_and_unsubscribe(self):
        plugins.subscribe_event(self.conn, "com.example.letterboxd-import", "rating_changed")
        self.assertIn("rating_changed", plugins.list_event_subscriptions(self.conn, "com.example.letterboxd-import"))
        plugins.unsubscribe_event(self.conn, "com.example.letterboxd-import", "rating_changed")
        self.assertNotIn(
            "rating_changed", plugins.list_event_subscriptions(self.conn, "com.example.letterboxd-import")
        )


class ErrorHandlingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.conn, self.db_path, self._tmp = temp_library()
        plugins.install_plugin(self.conn, make_manifest())
        plugins.grant_permission(self.conn, "com.example.letterboxd-import", "import_data")
        plugins.grant_permission(self.conn, "com.example.letterboxd-import", "register_commands")
        plugins.enable_plugin(self.conn, "com.example.letterboxd-import")

    def tearDown(self) -> None:
        self.conn.close()
        self._tmp.cleanup()

    def test_error_count_increments(self):
        result = plugins.log_plugin_error(self.conn, "com.example.letterboxd-import", "boom")
        self.assertEqual(result["error_count"], 1)
        self.assertFalse(result["auto_disabled"])

    def test_auto_disables_after_threshold_and_notifies(self):
        for i in range(plugins.PLUGIN_ERROR_DISABLE_THRESHOLD - 1):
            result = plugins.log_plugin_error(self.conn, "com.example.letterboxd-import", f"boom {i}")
            self.assertFalse(result["auto_disabled"])
        result = plugins.log_plugin_error(self.conn, "com.example.letterboxd-import", "final boom")
        self.assertTrue(result["auto_disabled"])
        plugin = plugins.get_plugin(self.conn, "com.example.letterboxd-import")
        self.assertEqual(plugin["state"], "disabled")
        self.assertIn("consecutive errors", plugin["disabled_reason"])

        notifications = [n for n in list_notifications(self.conn) if n["category"] == "plugin_errors"]
        self.assertEqual(len(notifications), 1)
        self.assertIn("Letterboxd Import", notifications[0]["title"])

    def test_list_and_clear_errors(self):
        plugins.log_plugin_error(self.conn, "com.example.letterboxd-import", "one", context={"row": 3})
        plugins.log_plugin_error(self.conn, "com.example.letterboxd-import", "two")
        errors = plugins.list_plugin_errors(self.conn, "com.example.letterboxd-import")
        self.assertEqual(len(errors), 2)
        self.assertEqual(errors[-1]["context"], {"row": 3})

        plugin = plugins.clear_plugin_errors(self.conn, "com.example.letterboxd-import")
        self.assertEqual(plugin["error_count"], 0)
        self.assertEqual(plugins.list_plugin_errors(self.conn, "com.example.letterboxd-import"), [])


if __name__ == "__main__":
    unittest.main()
