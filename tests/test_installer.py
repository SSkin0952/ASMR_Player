import hashlib
import io
import tempfile
import unittest
import zipfile
from pathlib import Path
from scripts.install_luna import install, validate_archive


class InstallerTests(unittest.TestCase):
    def test_archive_rejects_escape_and_symlink(self):
        for name in ('../outside', '/outside', 'C:/outside', 'a/../../outside', 'a\\..\\..\\outside'):
            with self.subTest(name=name), tempfile.TemporaryDirectory() as temp:
                stream=io.BytesIO()
                with zipfile.ZipFile(stream,'w') as z:z.writestr(name,b'bad')
                stream.seek(0)
                with zipfile.ZipFile(stream) as z, self.assertRaises(ValueError):validate_archive(z,Path(temp))
        stream=io.BytesIO()
        with zipfile.ZipFile(stream,'w') as z:
            item=zipfile.ZipInfo('link');item.external_attr=0o120777<<16;z.writestr(item,'../outside')
        stream.seek(0)
        with tempfile.TemporaryDirectory() as temp, zipfile.ZipFile(stream) as z, self.assertRaises(ValueError):validate_archive(z,Path(temp))

    def test_local_archive_install_and_existing_config_preserved(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);archive=root/'official.zip'
            with zipfile.ZipFile(archive,'w') as z:
                z.writestr('LunaTranslator_x64/LunaTranslator.exe',b'test fixture')
                z.writestr('LunaTranslator_x64/LunaTranslator/test.py',b'original bytes')
            digest=hashlib.sha256(archive.read_bytes()).hexdigest()
            app=root/'app'
            with self.assertRaises(ValueError):install(app,archive,'0'*64)
            self.assertFalse((app/'tools/LunaTranslator-Windows').exists())
            exe=install(app,archive,digest)
            self.assertTrue(exe.is_file())
            self.assertEqual((exe.parent/'LunaTranslator/test.py').read_bytes(),b'original bytes')
            config=exe.parent/'userconfig/config.json';config.write_text('{"custom":true}')
            self.assertEqual(install(app,archive,digest),exe)
            self.assertEqual(config.read_text(),'{"custom":true}')
            self.assertFalse(list((app/'tools').glob('.luna-install-*')))
