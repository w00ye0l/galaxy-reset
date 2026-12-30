"""20대 병렬 초기화 시뮬레이션 테스트 (실기기 불필요, exe에 미포함).

V6._exec만 가짜 함대로 패치하고 run_command의 재시도·이탈 감지, run_fleet의
병렬 집계, 실패 기기 reboot 제외까지 실제 코드 경로를 그대로 검증한다.

주입 시나리오:
  - 20대 중 2대(SIM007, SIM013)는 파이프라인 중간에 '기기 이탈'
  - SIM015의 저장소 검사는 시간 초과로 완료를 검증할 수 없어 실패해야 함
  - 나머지는 2% 확률의 산발적 타임아웃 (재시도 가능한 작업은 복구)

사용법: python3 test_simulation.py          # 검증 모드 (진행률 화면 없음)
        python3 test_simulation.py --ui     # 진행률 화면 켜고 육안 확인
"""
import random
import subprocess
import sys
import threading
import time
from collections import defaultdict

import V6

random.seed(20)  # 재현 가능한 실행

SERIALS = ['SIM%03d' % i for i in range(20)]
MODEL_BY_SERIAL = {s: 'SM-S9%d8N' % (1 + i % 4) for i, s in enumerate(SERIALS)}

# 이탈 주입: 시리얼 -> 해당 기기의 N번째 adb 명령부터 '연결 끊김'
DROPPED = {'SIM007': 40, 'SIM013': 90}


class FakeFleet:
    def __init__(self):
        self.counts = defaultdict(int)
        self.lock = threading.Lock()
        self.installed = defaultdict(lambda: {'com.example.userapp'})
        self.just_timed_out = defaultdict(bool)
        self.step_at_drop = {}  # 이탈 시점에 돌고 있던 단계 라벨 기록용
        self.storage_timeouts = set()
        self.pair_screen = defaultdict(lambda: 'developer')

    def exec(self, cmd, timeout):
        time.sleep(random.uniform(0.002, 0.01))
        serial = V6._adb_serial(cmd)

        if serial is None:  # 'adb devices' 등
            if 'devices' in cmd:
                rows = ['List of devices attached'] + ['%s\tdevice' % s for s in SERIALS]
                return _cp(cmd, 0, '\n'.join(rows) + '\n')
            return _cp(cmd, 0, '')

        with self.lock:
            self.counts[serial] += 1
            count = self.counts[serial]

        dropped = serial in DROPPED and count >= DROPPED[serial]
        if dropped:
            if 'get-state' in cmd:
                return _cp(cmd, 1, '', 'error: device offline')
            return _cp(cmd, 1, '', "adb: device '%s' not found" % serial)

        if 'get-state' in cmd:
            return _cp(cmd, 0, 'device\n')
        storage_scan = cmd[-1] == 'com.forholiday.galaxyreset.StorageInspector'
        if storage_scan and serial == 'SIM015':
            with self.lock:
                self.storage_timeouts.add(serial)
            raise subprocess.TimeoutExpired(cmd, timeout)
        # Isolated transient errors recover on retry; repeated failures are covered by provisioning unit tests.
        if random.random() < 0.02 and not self.just_timed_out[serial]:
            self.just_timed_out[serial] = True
            if storage_scan:
                with self.lock:
                    self.storage_timeouts.add(serial)
            raise subprocess.TimeoutExpired(cmd, timeout)
        self.just_timed_out[serial] = False
        if 'ro.build.version.sdk' in cmd:
            return _cp(cmd, 0, '37\n')
        if 'get-current-user' in cmd:
            return _cp(cmd, 0, '0\n')
        if 'getprop' in cmd:
            return _cp(cmd, 0, MODEL_BY_SERIAL[serial] + '\n')
        if 'pm' in cmd and 'list' in cmd:
            return _cp(cmd, 0, ''.join('package:%s\n' % pkg for pkg in sorted(self.installed[serial])))
        if 'pm' in cmd and 'uninstall' in cmd:
            self.installed[serial].discard(cmd[-1])
            return _cp(cmd, 0, 'Success\n')
        if 'pm' in cmd and 'clear' in cmd:
            return _cp(cmd, 0, 'Success\n')
        if 'pm' in cmd and 'path' in cmd:
            return _cp(cmd, 0, 'package:/data/app/%s/base.apk\n' % cmd[-1])
        if 'pidof' in cmd:
            return _cp(cmd, 0, '1234\n')
        if 'settings' in cmd and 'get' in cmd and 'adb_wifi_enabled' in cmd:
            return _cp(cmd, 0, '1\n')
        if 'settings' in cmd and 'get' in cmd and 'adb_allowed_connection_time' in cmd:
            return _cp(cmd, 0, '0\n')
        if 'android.settings.APPLICATION_DEVELOPMENT_SETTINGS' in cmd:
            self.pair_screen[serial] = 'developer'
        if cmd[-1] == 'com.forholiday.galaxyreset/.MainActivity':
            self.pair_screen[serial] = 'ready'
        if 'input' in cmd and 'tap' in cmd:
            self.pair_screen[serial] = {'developer': 'wireless', 'wireless': 'code'}.get(self.pair_screen[serial], 'code')
        if cmd[3:5] == ['exec-out', 'cat'] and cmd[-1] == V6.phone_autostart.UI_FILE:
            labels = {'developer': ['무선 디버깅'], 'wireless': ['페어링 코드로 기기 페어링'],
                      'code': ['123456', '127.0.0.1:34567'], 'ready': ['권한 연결됨']}[self.pair_screen[serial]]
            package = V6.PHONE_APP_PACKAGE if self.pair_screen[serial] == 'ready' else 'com.android.settings'
            xml = '<?xml version="1.0"?><hierarchy><node class="android.widget.FrameLayout" bounds="[0,0][1080,2400]">' + ''.join('<node package="%s" text="%s" resource-id="%s" bounds="[100,800][900,900]" />' % (package, t, 'com.android.settings:id/pairing_code' if t == '123456' else 'com.android.settings:id/ip_addr' if ':' in t else '') for t in labels) + '</node></hierarchy>'
            return _cp(cmd, 0, xml)
        if 'com.forholiday.galaxyreset.PAIR_FROM_USB' in cmd:
            return _cp(cmd, 0, 'Broadcast completed: result=0, data="PAIRED"\n')
        if cmd[3] == 'install-multiple':
            self.installed[serial].add(V6.NMAP_PACKAGE)
            return _cp(cmd, 0, 'Success\n')
        if cmd[3] == 'install':
            pkg = {'nmap.apk': 'com.nhn.android.nmap', 'filemanager.apk': 'com.alphainventor.filemanager',
                   **{filename: pkg for pkg, filename in {**V6.PHONE_APK_FILES, **V6.HOME_APK_FILES}.items()}
                   }.get(cmd[-1].replace('\\', '/').rsplit('/', 1)[-1])
            if pkg:
                self.installed[serial].add(pkg)
            return _cp(cmd, 0, 'Success\n')
        if 'resolve-activity' in cmd:
            return _cp(cmd, 0, 'com.nhn.android.nmap/com.naver.map.LaunchActivity\n')
        if 'am' in cmd and 'start' in cmd and any('com.nhn.android.nmap/' in item for item in cmd):
            return _cp(cmd, 0, 'Status: ok\n')
        if 'dumpsys' in cmd and 'package' in cmd:
            version = V6.load_nmap_bundle()['versionCode'] if cmd[-1] == V6.NMAP_PACKAGE else V6.load_filemanager_bundle()['versionCode'] if cmd[-1] == V6.FILEMANAGER_PACKAGE else V6.load_phone_bundle()[cmd[-1]]['versionCode']
            permission = 'android.permission.CHANGE_CONFIGURATION: granted=true\n' if cmd[-1] == V6.LANGUAGE_PACKAGE else ''
            return _cp(cmd, 0, 'versionCode=%s minSdk=30\n' % version + permission)
        if cmd[3:7] == ['shell', 'cmd', 'appops', 'get']:
            return _cp(cmd, 0, 'WRITE_SETTINGS: allow\n')
        if 'LanguageHomePlacement' in cmd[-1]:
            assert not cmd[-1].endswith('--clear-search-bar'), '검색바 설정은 초기화 대상이 아닙니다.'
            return _cp(cmd, 0, 'SUCCESS:MAIN_HOME_LAYOUT\n')
        if cmd[-2:] == ['EsimManager', 'delete-all']:
            return _cp(cmd, 0, 'SUCCESS:NO_ESIM:No eSIM profiles found\n')
        if cmd[-1] == 'RecentTasksCleaner':
            return _cp(cmd, 0, 'SUCCESS:RECENTS_EMPTY\n')
        if cmd[-1] == 'com.forholiday.galaxyreset.StorageInspector':
            return _cp(cmd, 0, 'STORAGE_SCAN_V1\nFILES=0\nMARKERS=0\nERRORS=0\nEND_STORAGE_SCAN_V1\n')
        if 'find' in cmd:
            return _cp(cmd, 0, '')
        if 'settings' in cmd and 'screen_off_timeout' in cmd and 'get' in cmd:
            return _cp(cmd, 0, '600000\n')
        if cmd[-2:] == ['wm', 'density']:
            return _cp(cmd, 0, 'Physical density: 600\n')
        if 'settings' in cmd and 'get' in cmd and cmd[-1] in ('font_scale', 'font_weight_adjustment', 'long_press_timeout'):
            return _cp(cmd, 0, {'font_scale': '1.0\n', 'font_weight_adjustment': '0\n', 'long_press_timeout': 'null\n'}[cmd[-1]])
        if 'dumpsys' in cmd and 'account' in cmd:
            return _cp(cmd, 0, 'User UserInfo{0:Owner:13}:\n  Accounts: 0\n')
        if 'dumpsys' in cmd:
            return _cp(cmd, 0, 'Widgets:\nHosts:\n')
        return _cp(cmd, 0, 'SUCCESS\n')


def _cp(cmd, rc, out, err=''):
    return subprocess.CompletedProcess(cmd, returncode=rc, stdout=out, stderr=err)


def main():
    use_ui = '--ui' in sys.argv
    fleet = FakeFleet()

    # ---- 패치: _exec(유일한 subprocess 통로)과 sleep(런처 대기 축소)만 ----
    V6._exec = fleet.exec
    real_sleep = time.sleep
    V6.time.sleep = lambda s: real_sleep(min(s, 0.02))

    log_buffer = V6.DeviceLogHandler()
    V6.logging.getLogger().addHandler(log_buffer)

    if not use_ui:
        # 진행률 화면 비활성 (isatty 검사로 자동 우회되지만 명시적으로)
        V6.ProgressConsole.start = lambda self, serials: False

    watchdog = threading.Timer(120, lambda: (_fail('워치독 120초 초과 — 행 발생'), ))
    watchdog.daemon = True
    watchdog.start()

    started = time.time()
    failures = V6.run_fleet(SERIALS, 'ja-JP')
    elapsed = time.time() - started
    watchdog.cancel()

    # ---- 단언 ----
    checks = []

    def check(name, ok, detail=''):
        checks.append((name, ok, detail))

    settled = len(SERIALS)  # run_fleet가 반환했다는 것 자체가 전원 정착의 1차 증거
    check('① 20대 전원 정착 (행 없음, %.1fs)' % elapsed, True)

    check('② 이탈 2대가 실패로 기록', set(DROPPED) <= set(failures),
          '실패 목록: %s' % list(failures))
    for serial in DROPPED:
        reason = failures.get(serial, '')
        check('   %s 실패 사유에 단계명 포함' % serial,
              '중 실패' in reason and '기기 연결 끊김' in reason, reason)

    check('③ 저장소 검사 시간 초과는 완료로 처리하지 않음',
          'SIM015' in fleet.storage_timeouts and all(
              s in failures and '내부 저장소' in failures[s] and '시간 초과' in failures[s]
              for s in fleet.storage_timeouts - set(DROPPED)), '저장소 시간 초과: %s' % sorted(fleet.storage_timeouts))
    expected_failures = set(DROPPED) | fleet.storage_timeouts
    healthy = [s for s in SERIALS if s not in expected_failures]
    wrongly_failed = [s for s in healthy if s in failures]
    check('   재시도 가능한 산발 타임아웃은 복구',
          not wrongly_failed, '오판 실패: %s' % wrongly_failed)

    survivors = [s for s in SERIALS if s not in failures]
    check('④ reboot 대상에서 이탈·저장소 검증 실패 기기 제외',
          set(failures) == expected_failures and set(survivors) == set(healthy))

    tail = log_buffer.tail('SIM007')
    only_sim007 = all('SIM007' in line or '[' not in line for line in tail)
    check('⑤ 실패 기기 로그 tail 존재 + 해당 기기 것만', bool(tail) and only_sim007,
          '%d줄' % len(tail))

    # scan_devices가 문제 상태를 버리지 않는지
    def fake_scan_exec(cmd, timeout):
        return _cp(cmd, 0, 'List of devices attached\n'
                           'GOOD1\tdevice\nBAD1\tunauthorized\nBAD2\toffline\n')
    V6._exec = fake_scan_exec
    ready, problems = V6.scan_devices()
    check('⑥ scan_devices가 unauthorized/offline을 problems로 보고',
          ready == ['GOOD1'] and sorted(p[1] for p in problems) == ['offline', 'unauthorized'],
          'ready=%s problems=%s' % (ready, problems))

    print()
    print('=' * 64)
    failed = 0
    for name, ok, detail in checks:
        mark = 'PASS' if ok else 'FAIL'
        failed += 0 if ok else 1
        print('[%s] %s%s' % (mark, name, ('  — ' + detail) if detail and not ok else ''))
    print('=' * 64)
    print('결과: %d/%d 통과' % (len(checks) - failed, len(checks)))
    sys.exit(1 if failed else 0)


def _fail(msg):
    print('FATAL:', msg)
    import os
    os._exit(2)


if __name__ == '__main__':
    main()
