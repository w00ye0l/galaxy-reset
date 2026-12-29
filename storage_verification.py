"""Fail-closed parser for the shared Android filesystem inspector."""
import base64
from dataclasses import dataclass
import re

ROOT = '/storage/emulated/0'
LIMIT = 8


@dataclass(frozen=True)
class Inventory:
    files: int
    markers: int
    errors: int
    blocked: tuple
    samples: tuple

    @property
    def verified_empty(self):
        return self.files == 0 and self.errors == 0


def _path(encoded):
    value = base64.b64decode(encoded, validate=True).decode('utf-8')
    if value != ROOT and not value.startswith(ROOT + '/'):
        raise ValueError('저장소 검사 경로 형식 오류')
    return value


def parse_inventory(output):
    try:
        lines = output.strip().splitlines()
        if len(lines) < 5 or lines[0] != 'STORAGE_SCAN_V1' or lines[-1] != 'END_STORAGE_SCAN_V1':
            raise ValueError('저장소 검사 결과가 불완전합니다.')
        counts, blocked, samples = {}, [], []
        for line in lines[1:-1]:
            key, value = line.split('=', 1)
            if key in ('FILES', 'MARKERS', 'ERRORS'):
                if key in counts or not re.fullmatch(r'0|[1-9][0-9]*', value):
                    raise ValueError('저장소 검사 숫자 형식 오류')
                counts[key] = int(value)
            elif key == 'BLOCKED':
                path, reason = value.rsplit(':', 1)
                if not re.fullmatch(r'[A-Za-z0-9_$]+', reason):
                    raise ValueError('저장소 오류 경로 형식 오류')
                blocked.append(_path(path))
            elif key == 'SAMPLE':
                samples.append(_path(value))
            else:
                raise ValueError('알 수 없는 저장소 검사 결과')
        if set(counts) != {'FILES', 'MARKERS', 'ERRORS'} or len(blocked) != min(LIMIT, counts['ERRORS']) or len(samples) != min(LIMIT, counts['FILES']):
            raise ValueError('저장소 검사 집계 불일치')
        return Inventory(counts['FILES'], counts['MARKERS'], counts['ERRORS'], tuple(blocked), tuple(samples))
    except (ValueError, UnicodeError) as error:
        raise RuntimeError('내부 저장소 검사 결과 확인 실패: ' + str(error)) from error


def recoverable_packages(inventory):
    return {'com.samsung.android.video'} if recoverable_kinds(inventory) else set()


def recoverable_kinds(inventory):
    roots = {kind: ROOT + '/Android/' + kind + '/com.samsung.android.video' for kind in ('data', 'obb')}
    return {kind for kind, root in roots.items() if any(path == root or path.startswith(root + '/') for path in inventory.blocked)}


def problem(inventory):
    details = []
    if inventory.files:
        details.append('실제 잔여 파일 %d개' % inventory.files)
    if inventory.errors:
        details.append('조회·검증 불가 %d건: %s' % (inventory.errors, ', '.join(inventory.blocked)))
    return '내부 저장소 확인 필요 · ' + ' · '.join(details)
