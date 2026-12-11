from pathlib import Path
import json
import os
import tempfile
import unittest
from asmr_player.cache import cache_file, save_index, load_index, MAX_AGE
from asmr_player.library import scan_projects, ScanCancelled


class ImportCacheTests(unittest.TestCase):
    def test_progress_cache_roundtrip_expiry_corruption_and_refresh(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp) / 'data'
            root = Path(temp) / '音频库'
            for name in ['项目③', '项目⑩']:
                folder = root / name / '音轨'
                folder.mkdir(parents=True)
                (folder / '01.PNG').touch()
            events = []
            projects, warnings = scan_projects(root, lambda *event: events.append(event))
            self.assertEqual(events[0][:2], (0, 2))
            self.assertEqual(events[-1][:2], (2, 2))
            self.assertEqual(warnings, [])
            save_index(home, root, projects)
            self.assertEqual(load_index(home, root), projects)
            other = Path(temp) / 'other'
            self.assertIsNone(load_index(home, other))
            (root / '新增项目').mkdir()
            self.assertIsNone(load_index(home, root))
            refreshed, _ = scan_projects(root)
            save_index(home, root, refreshed)
            self.assertEqual(len(load_index(home, root)), 3)
            target = cache_file(home, root)
            data = json.loads(target.read_text(encoding='utf-8'))
            self.assertIsNone(load_index(home, root, now=data['saved_at'] + MAX_AGE + 1))
            target.write_text('{broken', encoding='utf-8')
            self.assertIsNone(load_index(home, root))

    def test_symbol_directory_rename_rebuilds_even_with_unchanged_root_timestamp(self):
        with tempfile.TemporaryDirectory() as temp:
            base=Path(temp);root=base/'library';old=root/'old';old.mkdir(parents=True)
            projects,_=scan_projects(root);save_index(base/'data',root,projects)
            stat=root.stat()
            old.rename(root/'■◆新项目')
            os.utime(root,ns=(stat.st_atime_ns,stat.st_mtime_ns))
            self.assertIsNone(load_index(base/'data',root))
            projects,_=scan_projects(root);save_index(base/'data',root,projects)
            self.assertEqual(load_index(base/'data',root)[0].path.name,'■◆新项目')

    def test_cancel_before_scanning(self):
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaises(ScanCancelled):
                scan_projects(temp, cancelled=lambda: True)

    def test_empty_library_reports_finished(self):
        with tempfile.TemporaryDirectory() as temp:
            events = []
            self.assertEqual(scan_projects(temp, lambda *event: events.append(event)), ([], []))
            self.assertEqual(events[0][:2], (0, 0))


class WindowsAliasTests(unittest.TestCase):
    @unittest.skipUnless(os.name=='nt','Windows path aliases')
    def test_short_path_scan_roundtrip_matches_canonical_library(self):
        import ctypes
        from ctypes import wintypes
        with tempfile.TemporaryDirectory(prefix='asmr-library-long-name-') as temp:
            root=Path(temp)/'library with long name';project=root/'project';project.mkdir(parents=True)
            (project/'cover.png').touch()
            api=ctypes.windll.kernel32.GetShortPathNameW
            api.argtypes=[wintypes.LPCWSTR,wintypes.LPWSTR,wintypes.DWORD];api.restype=wintypes.DWORD
            buffer=ctypes.create_unicode_buffer(32768)
            self.assertTrue(api(str(root),buffer,len(buffer)))
            alias=Path(buffer.value)
            projects,_=scan_projects(alias)
            self.assertEqual(projects[0].path,project.resolve())
            save_index(Path(temp)/'data',alias,projects)
            self.assertEqual(load_index(Path(temp)/'data',root),projects)
