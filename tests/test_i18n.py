import json
from pathlib import Path
import tkinter as tk
import unittest
from asmr_player.i18n import LocaleManager,UIStringVar,ChoiceVar


class LocaleTests(unittest.TestCase):
    def setUp(self):
        self.root=tk.Tcl()
        self.locale=LocaleManager(self.root)

    def test_catalog_keys_and_placeholders_match(self):
        catalogs=self.locale.catalogs
        self.assertEqual(set(catalogs['zh_CN']),set(catalogs['en']))
        self.assertEqual(set(catalogs['zh_CN']),set(catalogs['ja']))
        import re
        for key in catalogs['zh_CN']:
            expected=sorted(re.findall(r'\{\d+\}',key))
            for lang in ('en','ja'):
                self.assertEqual(expected,sorted(re.findall(r'\{\d+\}',catalogs[lang][key])))

    def test_live_status_templates_and_model_choice_remain_stable(self):
        status=UIStringVar(self.root,value='导入完成 · 12 个项目 · 已缓存')
        choice=ChoiceVar(self.root,value='自动检测')
        self.locale.switch('en')
        self.assertEqual(status.get(),'Imported 12 projects · Cached')
        self.assertEqual(choice.get(),'自动检测')
        self.assertEqual(tk.StringVar.get(choice),'Auto detect')
        self.locale.switch('ja')
        self.assertEqual(status.get(),'12 件を読み込み · 保存済み')
        self.assertEqual(choice.get(),'自动检测')
        choice.set('日语');self.assertEqual(choice.get(),'日语')
        self.locale.switch('en');self.assertEqual(tk.StringVar.get(choice),'Japanese')
        self.assertEqual(choice.get(),'日语')

    def test_arbitrary_paths_are_preserved(self):
        self.locale.switch('en')
        path='Library/■◆日文版/播放.wav'
        self.assertEqual(self.locale.tr(path),path)
        self.assertEqual(self.locale.tr('播放'),'Play')
