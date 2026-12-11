from dataclasses import dataclass
import html
import re


@dataclass(frozen=True)
class Cue:
    start: int
    end: int
    text: str


def timestamp(value):
    parts = value.replace(',', '.').split(':')
    if len(parts) not in (2, 3):
        raise ValueError('Invalid timestamp')
    seconds = float(parts[-1]) + int(parts[-2]) * 60
    if len(parts) == 3:
        seconds += int(parts[0]) * 3600
    return round(seconds * 1000)


def parse_vtt(text):
    text = text.lstrip('\ufeff').replace('\r\n', '\n').replace('\r', '\n')
    cues = []
    for block in re.split(r'\n\s*\n', text):
        lines = block.strip().splitlines()
        if not lines or lines[0].startswith(('NOTE', 'STYLE', 'REGION')):
            continue
        for index, line in enumerate(lines):
            if '-->' not in line:
                continue
            try:
                left, right = line.split('-->', 1)
                start, end = timestamp(left.strip()), timestamp(right.strip().split()[0])
            except (ValueError, IndexError):
                break
            caption = '\n'.join(lines[index + 1:])
            caption = re.sub(r'<br\s*/?>', '\n', caption, flags=re.I)
            caption = html.unescape(re.sub(r'<[^>]+>', '', caption))
            if end > start:
                cues.append(Cue(start, end, caption))
            break
    return sorted(cues, key=lambda c: (c.start, c.end))


class Subtitles:
    def __init__(self, cues=()):
        self.cues = list(cues)
        self.index = 0
        self.active = []
        self.last = -1

    def at(self, position):
        if position < self.last:
            self.index, self.active = 0, []
        self.last = position
        while self.index < len(self.cues) and self.cues[self.index].start <= position:
            self.active.append(self.cues[self.index])
            self.index += 1
        self.active = [cue for cue in self.active if cue.end > position]
        return '\n'.join(cue.text for cue in self.active)
