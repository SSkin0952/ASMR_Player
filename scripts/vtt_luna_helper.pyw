from pathlib import Path
import sys
import os
import json
HOME = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HOME))
from asmr_player.translation import prepare_vtt, import_translation
from asmr_player.i18n import tk,filedialog,messagebox,LocaleManager

root = tk.Tk()
try: language=json.loads((HOME/'data/settings.json').read_text(encoding='utf-8')).get('ui_language','zh_CN')
except (OSError,ValueError,AttributeError): language='zh_CN'
locale=LocaleManager(root,language)
locale.set_title('Luna VTT 兼容副本与译文导入')
root.geometry('820x310')
root.configure(bg='#11151d')
root.resizable(False, False)


def prepare():
    paths = filedialog.askopenfilenames(parent=root, title='选择要翻译的非中文 VTT', filetypes=[('VTT 字幕', '*.vtt')])
    if not paths: return
    completed, errors = [], []
    for path in paths:
        try: completed.append(prepare_vtt(path, HOME / 'data/vtt-jobs',target={'zh_CN':'zh','ja':'ja','en':'en'}[locale.language]))
        except Exception as exc: errors.append(f'{Path(path).name}: {exc}')
    if completed: os.startfile(str((HOME / 'data/vtt-jobs').resolve()))
    messagebox.showinfo('兼容副本', f'已准备 {len(completed)} 个文件。\n在任务文件夹中选择 VTT 交给 Luna 的文件翻译。\n译文完成后点“导入译文”。\n' + '\n'.join(errors), parent=root)


def apply():
    path = filedialog.askopenfilename(parent=root, title='选择任务文件夹中 Luna 输出的 luna_*.vtt', initialdir=str(HOME / 'data/vtt-jobs'), filetypes=[('VTT 字幕', '*.vtt')])
    if not path: return
    try:
        target = import_translation(path)
        messagebox.showinfo('已导入', f'{target}\n\n回到播放器点“重载字幕”。原字幕保留。', parent=root)
    except Exception as exc:
        messagebox.showerror('未导入', str(exc), parent=root)


tk.Label(root, text='VTT 翻译辅助', bg='#11151d', fg='#edf1f5', font=('Microsoft YaHei UI', 18, 'bold')).pack(pady=(20, 10))
tk.Label(root, text='① 选取字幕生成单行兼容副本 → ② 在 Luna 中翻译 → ③ 导入译文\n只处理你选取的文件；原 VTT 与时间轴保留，不覆盖已有译文。', bg='#11151d', fg='#93a2b7', font=('Microsoft YaHei UI', 10)).pack(pady=10)
tk.Label(root,text=locale.tr('翻译目标：{0}').format({'zh_CN':'中文','ja':'日本語','en':'English'}[locale.language]),bg='#11151d',fg='#edf1f5').pack()
row=tk.Frame(root,bg='#11151d');row.pack(pady=15)
for text, action in [('准备兼容 VTT', prepare), ('导入译文', apply)]:
    tk.Button(row,text=text,command=action,bg='#f5b39b',fg='#2b211e',relief='flat',padx=22,pady=10,font=('Microsoft YaHei UI',10)).pack(side='left',padx=10)
root.mainloop()
