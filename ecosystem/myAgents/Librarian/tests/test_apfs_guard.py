"""Unit tests for apfs_guard."""

from __future__ import annotations

import errno
import sys
from types import SimpleNamespace
import unittest
from unittest import mock

from librarian import apfs_guard


class TestConstants(unittest.TestCase):
    def test_constant_values(self) -> None:
        self.assertEqual(apfs_guard.SF_DATALESS, 0x40000000)
        self.assertEqual(apfs_guard.IOPOL_TYPE_VFS_MATERIALIZE_DATALESS_FILES, 3)
        self.assertEqual(apfs_guard.IOPOL_SCOPE_THREAD, 1)
        self.assertEqual(apfs_guard.IOPOL_MATERIALIZE_DATALESS_FILES_OFF, 1)


class TestIsDataless(unittest.TestCase):
    def test_flag_set(self) -> None:
        self.assertTrue(apfs_guard.is_dataless(SimpleNamespace(st_flags=0x40000000)))
        self.assertTrue(apfs_guard.is_dataless(SimpleNamespace(st_flags=0x40000000 | 0x01)))

    def test_flag_unset(self) -> None:
        self.assertFalse(apfs_guard.is_dataless(SimpleNamespace(st_flags=0)))
        self.assertFalse(apfs_guard.is_dataless(SimpleNamespace(st_flags=0x00000002)))

    def test_missing_st_flags(self) -> None:
        self.assertFalse(apfs_guard.is_dataless(SimpleNamespace()))


class TestIsNotDownloadedError(unittest.TestCase):
    def test_edeadlk(self) -> None:
        err = OSError(errno.EDEADLK, "Resource deadlock avoided")
        self.assertTrue(apfs_guard.is_not_downloaded_error(err))

    def test_other_errno(self) -> None:
        self.assertFalse(apfs_guard.is_not_downloaded_error(OSError(errno.ENOENT, "No such file")))
        self.assertFalse(apfs_guard.is_not_downloaded_error(OSError(errno.EPERM, "Operation not permitted")))
        self.assertFalse(apfs_guard.is_not_downloaded_error(OSError("generic")))


class TestNoDatalessHydration(unittest.TestCase):
    def test_enter_exit_and_policy_restore(self) -> None:
        if sys.platform == "darwin":
            fns = apfs_guard._load_iopolicies()
            self.assertIsNotNone(fns)
            get_fn, _ = fns
            before = get_fn(
                apfs_guard.IOPOL_TYPE_VFS_MATERIALIZE_DATALESS_FILES,
                apfs_guard.IOPOL_SCOPE_THREAD,
            )
            with apfs_guard.no_dataless_hydration():
                during = get_fn(
                    apfs_guard.IOPOL_TYPE_VFS_MATERIALIZE_DATALESS_FILES,
                    apfs_guard.IOPOL_SCOPE_THREAD,
                )
                self.assertEqual(during, apfs_guard.IOPOL_MATERIALIZE_DATALESS_FILES_OFF)
            after = get_fn(
                apfs_guard.IOPOL_TYPE_VFS_MATERIALIZE_DATALESS_FILES,
                apfs_guard.IOPOL_SCOPE_THREAD,
            )
            self.assertEqual(after, before)
        else:
            with apfs_guard.no_dataless_hydration():
                pass

    def test_restores_on_exception(self) -> None:
        get_mock = mock.Mock(return_value=0)
        set_mock = mock.Mock(return_value=0)
        with mock.patch.object(apfs_guard, "_load_iopolicies", return_value=(get_mock, set_mock)):
            with self.assertRaises(RuntimeError):
                with apfs_guard.no_dataless_hydration():
                    raise RuntimeError("boom")

        get_mock.assert_called_once_with(3, 1)
        self.assertEqual(set_mock.call_args_list, [mock.call(3, 1, 1), mock.call(3, 1, 0)])

    def test_noop_on_non_darwin(self) -> None:
        with mock.patch.object(sys, "platform", "linux"):
            self.assertIsNone(apfs_guard._load_iopolicies())
            with apfs_guard.no_dataless_hydration():
                pass

    def test_noop_when_symbol_missing(self) -> None:
        fake_libc = SimpleNamespace(getiopolicy_np=lambda t, s: 0)
        with mock.patch.object(sys, "platform", "darwin"), mock.patch.object(
            apfs_guard.ctypes, "CDLL", return_value=fake_libc
        ):
            self.assertIsNone(apfs_guard._load_iopolicies())
            with apfs_guard.no_dataless_hydration():
                pass


if __name__ == "__main__":
    unittest.main()
