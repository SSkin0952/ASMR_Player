"""Prepare simple VTT copies for Luna and safely import their translated output."""
from pathlib import Path
import hashlib
from html import escape
import json
from .subtitles import parse_vtt


def vtt_time(ms):
    seconds, milliseconds = divmod(ms, 1000)
    return f'{seconds // 3600:02}:{seconds // 60 % 60:02}:{seconds % 60:02}.{milliseconds:03}'


def render_vtt(cues, note=None):
    header = 'WEBVTT\n\n' if note is None else f'WEBVTT\n\nNOTE {note}\n\n'
    blocks = []
    for cue in cues:
        text = '\n'.join(escape(line, quote=False) for line in cue.text.splitlines() if line.strip())
        blocks.append(f'{vtt_time(cue.start)} --> {vtt_time(cue.end)}\n{text}')
    return header + '\n\n'.join(blocks) + '\n'


def prepare_vtt(source, jobs_home, target='zh'):
    if target not in ('zh','ja','en'):raise ValueError('Unsupported target language')
    source = Path(source).resolve()
    raw = source.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    cues = parse_vtt(raw.decode('utf-8-sig'))
    if not cues:
        raise ValueError('VTT 中没有有效字幕')
    key = hashlib.sha256((str(source) + digest + ('' if target=='zh' else '|'+target)).encode('utf-8')).hexdigest()[:20]
    job = Path(jobs_home) / key
    job.mkdir(parents=True, exist_ok=True)
    target_language=target
    target = job / source.name
    blocks = [f'{vtt_time(c.start)} --> {vtt_time(c.end)}\n' + ' '.join(c.text.split()) for c in cues]
    # No trailing blank block: matches Luna parsevtt's three-lines-per-cue reader.
    target.write_text('WEBVTT\n\n' + '\n\n'.join(blocks) + '\n', encoding='utf-8')
    (job / 'job.json').write_text(json.dumps({'source': str(source), 'sha256': digest,'target':target_language}, ensure_ascii=False), encoding='utf-8')
    return target


def import_translation(translated):
    translated = Path(translated).resolve()
    info = json.loads((translated.parent / 'job.json').read_text(encoding='utf-8'))
    source = Path(info['source'])
    raw = source.read_bytes()
    if hashlib.sha256(raw).hexdigest() != info['sha256']:
        raise ValueError('原字幕已更改，请重新准备兼容副本')
    if translated.name != 'luna_' + source.name:
        raise ValueError('请选择此任务中 Luna 生成的 luna_字幕文件')
    original = parse_vtt(raw.decode('utf-8-sig'))
    text = translated.read_text(encoding='utf-8-sig')
    output = parse_vtt(text)
    if [(c.start, c.end) for c in original] != [(c.start, c.end) for c in output]:
        raise ValueError('译文字幕数量或时间轴与原文不一致，未导入')
    language=info.get('target','zh')
    if language not in ('zh','ja','en'):raise ValueError('Unsupported target language')
    target = source.with_name(source.stem + '.'+language+'.vtt')
    # Never overwrite the original or an existing translation.
    with target.open('x', encoding='utf-8') as file:
        file.write(text)
    return target
