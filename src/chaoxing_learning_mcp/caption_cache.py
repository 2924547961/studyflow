"""Local reuse of subtitle cues already loaded in an owned course browser."""

import hashlib
import json
import os
import re
import tempfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from pathlib import Path
from threading import BoundedSemaphore
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit


_ROOT = Path(os.environ.get('LOCALAPPDATA') or Path.home() / '.cache') / 'StudyFlow' / 'captions-v1'
_MAX_BYTES = 8 * 1024 * 1024
_WRITER = ThreadPoolExecutor(max_workers=1, thread_name_prefix='caption-cache')
_WRITE_SLOTS = BoundedSemaphore(4)
_FIELDS = (('courseid',), ('clazzid', 'classid'), ('chapterid', 'knowledgeid'))


def chapter_from_url(url):
    try:
        parsed = urlsplit(url)
        host = parsed.hostname or ''
    except ValueError:
        return None
    if (parsed.scheme != 'https' or not (host == 'chaoxing.com' or host.endswith('.chaoxing.com'))
            or parsed.username is not None or parsed.password is not None):
        return None
    query = parse_qsl(parsed.query, keep_blank_values=True)
    chapter = []
    for aliases in _FIELDS:
        values = {value for name, value in query if name.lower() in aliases}
        if len(values) != 1:
            return None
        value = values.pop()
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', value):
            return None
        chapter.append(value)
    return tuple(chapter)


def scope_for(username, chapter):
    if not username or chapter is None:
        return None
    return hashlib.sha256(json.dumps([username, *chapter]).encode('utf-8')).hexdigest()


def _sanitized_source(url, chapter):
    if chapter is None or chapter_from_url(url) != chapter:
        return ''
    parsed = urlsplit(url)
    if parsed.path not in ('/mycourse/studentstudy', '/studentstudy'):
        return ''
    query = urlencode(dict(zip(('courseId', 'clazzid', 'chapterId'), chapter)))
    return urlunsplit(('https', parsed.hostname, parsed.path, query, ''))


def evidence_record(url, chapter, tracks):
    source = _sanitized_source(url, chapter)
    if not source or not isinstance(tracks, list):
        return None
    clean = []
    for track in tracks:
        if not isinstance(track, dict) or track.get('kind') not in ('subtitles', 'captions'):
            continue
        cues = track.get('cues')
        if not isinstance(cues, list):
            continue
        filtered = []
        for cue in cues:
            if not isinstance(cue, dict):
                continue
            start, end, text = cue.get('start'), cue.get('end'), cue.get('text')
            if (type(start) in (int, float) and type(end) in (int, float)
                    and 0 <= start <= end <= 86400 and isinstance(text, str) and text.strip()):
                filtered.append({'start': start, 'end': end, 'text': text})
        if filtered:
            label = track.get('label')
            clean.append({'label': label[:200] if isinstance(label, str) else '',
                          'kind': track['kind'], 'cues': filtered})
    return {'source': source, 'tracks': clean} if clean else None


def queue_save(scope, record):
    if scope is None or record is None or not _WRITE_SLOTS.acquire(blocking=False):
        return
    try:
        future = _WRITER.submit(_write, scope, record)
    except RuntimeError:
        _WRITE_SLOTS.release()
    else:
        future.add_done_callback(lambda _: _WRITE_SLOTS.release())


def _write(scope, record):
    try:
        payload = json.dumps({'scope': scope, **record}, ensure_ascii=False).encode('utf-8')
    except UnicodeEncodeError:
        return
    if len(payload) > _MAX_BYTES:
        return
    temporary = None
    try:
        _ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=_ROOT, prefix='captions-', suffix='.tmp', delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(payload)
        temporary.replace(_ROOT / (scope + '.json'))
    except OSError:
        pass
    finally:
        if temporary is not None:
            with suppress(OSError):
                temporary.unlink(missing_ok=True)


def load(scope, chapter):
    if scope is None:
        return None
    try:
        with (_ROOT / (scope + '.json')).open('rb') as handle:
            data = handle.read(_MAX_BYTES + 1)
        if len(data) > _MAX_BYTES:
            return None
        record = json.loads(data)
    except (OSError, ValueError, RecursionError):
        return None
    if not isinstance(record, dict) or record.get('scope') != scope or not isinstance(record.get('source'), str):
        return None
    return evidence_record(record['source'], chapter, record.get('tracks'))
