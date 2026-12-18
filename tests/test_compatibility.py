"""No live desktop actions, notifications or private logs in these tests."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch
import zipfile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'desktop'))
import compat as guard
import compat_backup as backup
import install_compat

BUILD = dict(version='1.0',revision='a',installed=1000)
NEXT = dict(version='1.1',revision='b',installed=2000)
UI = dict(window='ok',navigation='ok',wallpaper='ok',dot='not-loaded',meterPage='closed')
OLD = dict(verified=BUILD,build=BUILD,session=1)
OK = dict(result='ok',time=10)


class GuardTest(unittest.TestCase):
    def setUp(self):
        self.version = self.enterContext(patch.object(guard,'version',return_value=NEXT))
        self.runtime = self.enterContext(patch.object(guard,'runtime',return_value=('ready',2)))
        self.stats = self.enterContext(patch.object(guard,'statistics',return_value=OK))
        self.ui = self.enterContext(patch.object(guard,'inspect_ui',return_value=UI))
        self.sleep = self.enterContext(patch.object(guard.time,'sleep'))
        self.control = self.enterContext(patch.object(guard,'control',return_value=True))
        self.save = self.enterContext(patch.object(backup,'save'))
        self.send = self.enterContext(patch.object(guard.subprocess,'run',return_value=Mock(returncode=0)))
        self.folder = Path(self.enterContext(TemporaryDirectory()))
        self.pause = self.folder/'pause'
        self.enterContext(patch.object(guard,'PAUSE',self.pause))

    def test_upgrade_rechecks_and_notifies_once(self):
        state = guard.check(OLD)
        self.assertEqual(state['verified'],NEXT)
        self.save.assert_called_once_with(NEXT)
        state['notice'] = guard.notification(state,OLD)
        self.assertTrue(state['notice'])
        guard.notification(state,state)
        self.send.assert_called_once()
        self.control.assert_not_called()

    def test_closed_or_wrong_client_never_starts_anything(self):
        for mode in ('offline','pending-restart','paused','other-theme'):
            self.runtime.return_value = (mode,None)
            state = guard.check(OLD)
            self.assertEqual(state['result'],'waiting')
            self.assertEqual(state['verified'],BUILD)
        self.ui.assert_not_called()
        self.control.assert_not_called()
        self.save.assert_not_called()
        self.stats.assert_not_called()

    def test_version_changes_while_checking(self):
        self.ui.return_value = dict(UI,navigation='broken')
        self.version.side_effect = [NEXT,BUILD,BUILD]
        self.assertEqual(guard.check(OLD)['result'],'waiting')
        self.control.assert_not_called()
        self.save.assert_not_called()

    def test_transient_loss(self):
        self.ui.side_effect = [dict(UI,navigation='missing'),UI]
        self.assertEqual(guard.check(OLD)['result'],'waiting')
        self.control.assert_not_called()
        self.save.assert_not_called()

    def test_restore_orphan_after_stable_probe(self):
        self.ui.side_effect = [dict(window='unskinned')]*3 + [dict(UI,navigation='stopped'),UI]
        with patch.object(guard,'recover_wallpaper',return_value=True) as reconnect, \
             patch('install.matches',return_value=True):
            state = guard.check(OLD)
        reconnect.assert_called_once_with(NEXT,2)
        self.control.assert_called_with('start',guard.NAV_SERVICE)
        self.assertEqual(state['result'],'ok')
        self.assertEqual(state['verified'],NEXT)
        self.save.assert_called_once_with(NEXT)

    def test_missing_skin_during_page_load(self):
        self.ui.side_effect = [dict(window='unskinned'),UI]
        with patch.object(guard,'recover_wallpaper') as reconnect:
            self.assertEqual(guard.check(OLD)['result'],'waiting')
            reconnect.assert_not_called()

    def test_do_not_reconnect_unknown_or_paused_shell(self):
        with patch.object(guard,'recover_wallpaper') as reconnect:
            for status in ['layout-changed','unrecognized','waiting','inactive']:
                self.ui.return_value = dict(window=status)
                guard.check(OLD)
            self.ui.return_value = dict(window='unskinned')
            self.runtime.return_value = ('paused',2)
            guard.check(OLD)
            reconnect.assert_not_called()

    def test_failed_recovery_is_not_repeated_or_isolated(self):
        self.ui.return_value = dict(window='unskinned')
        with patch.object(guard,'recover_wallpaper',return_value=True) as reconnect:
            state = guard.check(OLD)
            self.assertTrue(state['recoveryAttempted'])
            self.assertEqual(guard.check(state)['result'],'failed')
            reconnect.assert_called_once()
        self.control.assert_not_called()
        self.save.assert_not_called()

    def test_running_watcher_never_duplicated(self):
        self.ui.return_value = dict(window='unskinned')
        with patch.object(guard,'watcher_running',return_value=True):
            self.assertEqual(guard.check(OLD)['result'],'failed')
        self.send.assert_not_called()

    def test_unrecognized_opaque_or_static_never_pauses_client(self):
        for ui in [dict(window='unrecognized'),dict(window='unavailable'),
                   dict(UI,dot='opaque'),dict(UI,wallpaper='static'),dict(UI,wallpaper='stalled')]:
            self.ui.return_value = ui
            state = guard.check(OLD)
            self.assertEqual(state['result'],'failed')
            self.assertEqual(state['verified'],BUILD)
        self.save.assert_not_called()
        self.control.assert_not_called()
        self.assertFalse(self.pause.exists())

    def test_confirmed_navigation_failure_only_stops_adapter(self):
        self.ui.return_value = dict(UI,navigation='broken')
        with patch('install.matches',return_value=True):
            state = guard.check(OLD)
        self.assertEqual(self.ui.call_count,3)
        self.control.assert_called_with('stop','codex-meter-navigation.service')
        self.assertEqual(state['verified'],BUILD)
        self.assertFalse(self.pause.exists())
        self.save.assert_not_called()
        state['notice'] = guard.notification(state,OLD)
        guard.notification(state,state)
        self.send.assert_called_once()

    def test_pause_only_unsafe_layer_and_keep_manual_control(self):
        self.ui.return_value = dict(UI,wallpaper='unsafe-layer')
        self.assertIn('壁纸',guard.check(OLD)['action'])
        self.assertEqual(self.pause.read_bytes(),b'paused')
        self.pause.write_bytes(b'user')
        guard.check(OLD)
        self.assertEqual(self.pause.read_bytes(),b'user')
        self.control.assert_not_called()

    def test_incomplete_checks_never_update_last_good(self):
        for ui in [dict(UI,navigation='collapsed'),dict(UI,wallpaper='reduced'),
                   dict(window='waiting'),dict(window='inactive')]:
            self.ui.return_value = ui
            self.assertEqual(guard.check(OLD)['result'],'waiting')
        self.ui.return_value = UI
        self.stats.return_value = dict(result='waiting-for-event')
        state = guard.check(OLD)
        self.assertEqual(state['result'],'waiting')
        state['notice'] = guard.notification(state,OLD)
        self.assertEqual(state['notice'][1],'update')
        self.control.assert_not_called()
        self.save.assert_not_called()

    def test_usage_mismatch_and_fallback(self):
        self.stats.return_value = dict(result='mismatch')
        with patch('install.matches',return_value=True):
            self.assertEqual(guard.check(OLD)['result'],'failed')
        self.assertEqual(self.stats.call_count,3)
        self.control.assert_called_with('stop',guard.NAV_SERVICE)
        self.save.assert_not_called()

    def test_unsafe_response_ignored(self):
        self.assertIsNone(guard.normalized({'window':'ok','navigation':'bad'}))
        self.assertEqual(guard.normalized(dict(UI,details='test')),UI)

    def test_notifications_retry_after_delivery_failure(self):
        state = guard.check(OLD)
        self.send.return_value.returncode = 1
        self.assertIsNone(guard.notification(state,OLD))
        self.send.return_value.returncode = 0
        self.assertTrue(guard.notification(state,OLD))
        self.assertEqual(self.send.call_count,2)

    def test_failed_backup_does_not_advance(self):
        self.save.side_effect = OSError('failure')
        state = guard.check(OLD)
        self.assertEqual(state['verified'],BUILD)
        self.assertEqual(state['result'],'failed')


class BackupTest(unittest.TestCase):
    def test_moved_workspace_keeps_relative_names(self):
        parent=Path(self.enterContext(TemporaryDirectory())).resolve()
        home=parent/'home'
        physical=parent/'data/chatGPT/meter'
        physical.mkdir(parents=True)
        home.mkdir()
        (home/'chatGPT').symlink_to(physical.parent)
        source=physical/'code.py'
        source.write_text('fixture')
        vault=home/'private'
        with patch.object(backup,'STATE',vault),patch.object(backup,'HOME',home),patch.object(backup,'ROOT',physical):
            backup.prepare()
            backup.save(BUILD,[source])
            names=backup.verified(vault/'last-good.zip')['sha256']
            self.assertEqual(list(names),['chatGPT/meter/code.py'])
            (home/'chatGPT').unlink()
            with self.assertRaises(ValueError):
                backup.save(NEXT,[source])
            self.assertEqual(backup.verified(vault/'last-good.zip')['build'],BUILD)

    def test_private_verified_two_generations(self):
        home = Path(self.enterContext(TemporaryDirectory())).resolve()
        vault = home/'private'
        src = home/'source.txt'
        with patch.object(backup,'STATE',vault),patch.object(backup,'HOME',home):
            backup.prepare()
            src.write_text('one')
            backup.save(BUILD,[src])
            backup.save(BUILD,[src])
            last, previous = vault/'last-good.zip',vault/'previous-good.zip'
            self.assertFalse(previous.exists())
            self.assertEqual(last.stat().st_mode & 0o077,0)
            src.write_text('two')
            backup.save(NEXT,[src])
            self.assertEqual(backup.verified(last)['build'],NEXT)
            self.assertEqual(backup.verified(previous)['build'],BUILD)
            with zipfile.ZipFile(previous) as z:
                self.assertEqual(z.read('source.txt'),b'one')
            last.write_bytes(b'damaged')
            backup.save(NEXT,[src])
            self.assertEqual(backup.verified(previous)['build'],BUILD)
            link = home/'other'
            link.symlink_to(src)
            with self.assertRaises(ValueError):
                backup.save(BUILD,[link])
            self.assertEqual(backup.verified(last)['build'],NEXT)

    def test_installer_refuses_a_conflicting_unit_before_writing(self):
        directory = Path(self.enterContext(TemporaryDirectory()))
        target = directory/install_compat.timer
        target.write_text('custom\n')
        with patch.object(install_compat,'UNITS',directory),patch.object(install_compat,'system') as system,\
                patch.object(sys,'argv',['guard','--install']),patch.object(install_compat.os,'umask'):
            with self.assertRaises(SystemExit):
                install_compat.main()
            self.assertEqual(list(directory.iterdir()),[target])
            system.assert_not_called()


if __name__ == '__main__':
    unittest.main()
