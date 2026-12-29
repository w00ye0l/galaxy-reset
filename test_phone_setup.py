"""PC → phone provisioning regressions. Never invokes real ADB or deletes device data."""
import hashlib
import base64
import json
import shlex
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch
import V6


class LauncherWidgetPolicyTests(unittest.TestCase):
    def test_console_version_follows_bundled_app(self):
        with patch.object(V6, 'load_phone_bundle', return_value={V6.PHONE_APP_PACKAGE: {'versionName': '1.2.3'}}):
            console = V6.ProgressConsole(19)
            self.assertIn('갤럭시 초기화 1.2.3', console._compose()[0])
            with self.assertLogs(level='INFO') as logs:
                V6.show_program_title()
            self.assertTrue(any('갤럭시 초기화 1.2.3' in message for message in logs.output))

    def test_invalid_title_never_reaches_native_console_api(self):
        with patch.object(V6, 'load_phone_bundle', return_value={V6.PHONE_APP_PACKAGE: {'versionName': object()}}):
            with self.assertRaisesRegex(RuntimeError, '프로그램 버전 정보 오류'):
                V6.show_program_title()

    @staticmethod
    def widget(index, package, options=''):
        return ('  [%d] id=%d\n provider=ProviderId{cmp:ComponentInfo{%s/.Widget}}\n'
                ' options=Bundle[{%s}]\n') % (index, index, package, options)

    def test_integrated_search_bar_is_allowed(self):
        dump = 'Widgets:\n' + self.widget(0, 'com.google.android.googlequicksearchbox',
                                          'searchIndicator=true, qsb_blur_mode=1') + 'Hosts:\n'
        self.assertEqual(set(), V6.launcher_widget_providers(dump))

    def test_partially_registered_hotseat_search_is_allowed(self):
        dump = 'Widgets:\n' + self.widget(0, 'com.google.android.googlequicksearchbox',
                                          'searchIndicator=true, hotseat_width=274') + 'Hosts:\n'
        self.assertEqual(set(), V6.launcher_widget_providers(dump))

    def test_weather_suggestions_and_ordinary_google_widgets_still_require_removal(self):
        packages = {'com.sec.android.daemonapp', 'com.samsung.android.smartsuggestions',
                    'com.google.android.googlequicksearchbox'}
        dump = 'Widgets:\n' + self.widget(0, 'com.google.android.googlequicksearchbox',
                                          'searchIndicator=true, qsb_blur_mode=1')
        dump += ''.join(self.widget(i, pkg) for i, pkg in enumerate(sorted(packages), 1))
        dump += 'Hosts:\n'
        self.assertEqual(packages, V6.launcher_widget_providers(dump))

    def test_unreadable_widget_section_still_fails(self):
        with self.assertRaisesRegex(RuntimeError, '위젯 영역 조회 실패'):
            V6.launcher_widget_providers('Error: permission denied')


class FontResetTests(unittest.TestCase):
    def run_font_reset(self, density='Physical density: 600\n', weight='0', hold='null'):
        def command(serial, args):
            output = density if args == ['shell', 'wm', 'density'] else weight if args[-1] == 'font_weight_adjustment' else hold if args[-1] == 'long_press_timeout' else '1.0'
            return subprocess.CompletedProcess(args, 0, output, '')
        with patch.object(V6, '_pc_required', side_effect=command) as run:
            V6.reset_font_settings('TEST')
        return run

    def test_display_zoom_and_bold_are_reset_and_checked(self):
        run = self.run_font_reset()
        run.assert_any_call('TEST', ['shell', 'wm', 'density', 'reset'])
        run.assert_any_call('TEST', ['shell', 'settings', '--user', '0', 'put', 'secure', 'font_weight_adjustment', '0'])
        run.assert_any_call('TEST', ['shell', 'settings', '--user', '0', 'delete', 'secure', 'long_press_timeout'])

    def test_zoom_or_bold_remaining_is_a_failure(self):
        with self.assertRaisesRegex(RuntimeError, '화면 확대'):
            self.run_font_reset(density='Physical density: 600\nOverride density: 720\n')
        with self.assertRaisesRegex(RuntimeError, '글자 굵기'):
            self.run_font_reset(weight='300')
        with self.assertRaisesRegex(RuntimeError, '길게 누르기'):
            self.run_font_reset(hold='1500')


class FakeDevice:
    def __init__(self):
        self.bundle = V6.load_phone_bundle()
        self.installed = {'com.nhn.android.nmap', 'com.alphainventor.filemanager',
                          *self.bundle}
        self.versions = {V6.PHONE_APP_PACKAGE: 7, V6.SHIZUKU_PACKAGE: 1086, V6.NMAP_PACKAGE: V6.load_nmap_bundle()['versionCode'], V6.FILEMANAGER_PACKAGE: V6.load_filemanager_bundle()['versionCode']}
        self.versions.update({pkg: self.bundle[pkg]['versionCode'] for pkg in V6.HOME_APK_FILES})
        self.calls = []
        self.sdk = '37'
        self.user = '0'
        self.wireless = '1'
        self.auth_timeout = '604800000'
        self.reject_timeout_change = False
        self.running = True
        self.install_failure = False
        self.grant_failure = False
        self.disabled = set()
        self.reject_enable = None
        self.ignore_enable = None

    def run(self, command, **kwargs):
        self.calls.append(list(command))
        a = command[3:]
        code, out, err = 0, '', ''
        if a[:4] == ['shell', 'pm', 'list', 'packages']:
            packages = self.installed - self.disabled if '-e' in a else self.installed
            out = ''.join('package:%s\n' % p for p in sorted(packages))
        elif a[:3] == ['shell', 'dumpsys', 'package']:
            out = ('codePath=/data/app/~~ABC=/moe.shizuku.privileged.api-XYZ==\n'
                   'primaryCpuAbi=arm64-v8a\nversionCode=%d minSdk=24\n' % self.versions[a[-1]])
            if a[-1] == V6.LANGUAGE_PACKAGE:
                out += 'android.permission.CHANGE_CONFIGURATION: granted=true\n'
        elif a[:1] in (['install'], ['install-multiple']):
            if self.install_failure:
                code, out = 1, 'Failure [INSTALL_FAILED_UPDATE_INCOMPATIBLE]'
            else:
                pkg = V6.NMAP_PACKAGE if a[0] == 'install-multiple' else {**{app['file']: pkg for pkg, app in self.bundle.items()},
                       'nmap.apk': 'com.nhn.android.nmap', 'filemanager.apk': 'com.alphainventor.filemanager'}[Path(a[-1]).name]
                self.installed.add(pkg)
                if pkg == V6.FILEMANAGER_PACKAGE: self.versions[pkg] = V6.load_filemanager_bundle()['versionCode']
                elif pkg == V6.NMAP_PACKAGE: self.versions[pkg] = V6.load_nmap_bundle()['versionCode']
                else: self.versions[pkg] = self.bundle[pkg]['versionCode']
                out = 'Success\n'
        elif a[:3] == ['shell', 'pm', 'path']:
            out = 'package:/data/app/%s/base.apk\n' % a[-1] if a[-1] in self.installed else ''
        elif a[:3] == ['shell', 'pm', 'uninstall']:
            self.installed.discard(a[-1]);out='Success\n'
        elif a[:3] == ['shell', 'getprop', 'ro.build.version.sdk']:
            out = self.sdk + '\n'
        elif a[:3] == ['shell', 'am', 'get-current-user']:
            out = self.user + '\n'
        elif a[:5] == ['shell', 'settings', 'put', 'global', 'adb_allowed_connection_time']:
            if not self.reject_timeout_change:
                self.auth_timeout = a[5]
        elif a[:4] == ['shell', 'settings', 'get', 'global']:
            out = (self.auth_timeout if a[4] == 'adb_allowed_connection_time' else self.wireless) + '\n'
        elif a[:3] == ['shell', 'pidof', 'shizuku_server']:
            code, out = (0, '2345\n') if self.running else (1, '')
        elif len(a) == 2 and 'libshizuku.so' in a[1]:
            self.running = True
        elif a[:3] == ['shell', 'pm', 'enable']:
            if a[-1] == self.reject_enable:code,out=1,'Error: enable denied'
            else:
                if a[-1] != self.ignore_enable:self.disabled.discard(a[-1])
                out='Package '+a[-1]+' new state: enabled\n'
        elif a[:3] == ['shell', 'pm', 'grant'] and self.grant_failure:
            code, err = 1, 'SecurityException: permission denied'
        elif a[:4] == ['shell', 'cmd', 'appops', 'get']:
            out = 'WRITE_SETTINGS: allow\n'
        elif len(a) == 2 and 'LanguageHomePlacement' in a[1]:
            out = 'SUCCESS:MAIN_HOME_LAYOUT\n'
        return subprocess.CompletedProcess(command, code, out, err)


class PhoneSetupTest(unittest.TestCase):
    def setUp(self):
        self.fake = FakeDevice()
        self.bundle = V6.load_phone_bundle()
        self.fake.versions[V6.PHONE_APP_PACKAGE] = self.bundle[V6.PHONE_APP_PACKAGE]['versionCode']
        self.mock = patch.object(V6, 'run_command', side_effect=self.fake.run)
        self.mock.start()
        pairing = patch.object(V6.phone_autostart, 'prepare'); pairing.start(); self.addCleanup(pairing.stop)
        sleep = patch.object(V6.time, 'sleep'); sleep.start(); self.addCleanup(sleep.stop)
        self.addCleanup(self.mock.stop)
        V6.POST_RUN_NOTICES.clear()

    def test_installs_both_phone_apps_when_missing(self):
        self.fake.installed -= {V6.PHONE_APP_PACKAGE, V6.SHIZUKU_PACKAGE}
        V6.ensure_essential_apps_installed('TEST')
        files = [Path(c[-1]).name for c in self.fake.calls if c[3] == 'install']
        self.assertEqual(files, ['galaxy-reset.apk', 'shizuku.apk'])
        self.assertTrue({V6.PHONE_APP_PACKAGE, V6.SHIZUKU_PACKAGE} <= self.fake.installed)
        self.assertFalse(any('uninstall' in c for c in self.fake.calls))

    def test_installs_missing_and_upgrades_old_embedded_home_apps(self):
        self.fake.installed.remove(V6.LANGUAGE_PACKAGE)
        self.fake.versions[V6.LOCARORA_PACKAGE] -= 1
        V6.ensure_essential_apps_installed('TEST')
        V6.ensure_essential_apps_installed('TEST')
        self.assertEqual([Path(c[-1]).name for c in self.fake.calls if c[3] == 'install'],
                         ['language.apk', 'locarora.apk'])
        self.assertTrue(any(V6.LANGUAGE_PACKAGE in c and 'android.permission.CHANGE_CONFIGURATION' in c
                            for c in self.fake.calls))

    def test_home_placement_uses_installed_phone_helper_and_requires_both_icons(self):
        V6.place_home_apps('TEST')
        self.assertTrue(self.fake.calls[-1][-1].endswith('LanguageHomePlacement'))
        self.assertIn('/data/app/' + V6.PHONE_APP_PACKAGE + '/base.apk', self.fake.calls[-1][-1])
        def incomplete(command, **kwargs):
            if 'LanguageHomePlacement' in command[-1]:
                return subprocess.CompletedProcess(command, 0, 'SUCCESS:LANGUAGE_ON_HOME\n', '')
            return self.fake.run(command, **kwargs)
        with patch.object(V6, 'run_command', side_effect=incomplete):
            with self.assertRaisesRegex(RuntimeError, '홈 배치 확인 필요'):
                V6.place_home_apps('TEST')

    def test_all_installed_essential_apps_are_enabled_even_without_updates(self):
        self.fake.disabled=set(self.fake.installed)
        V6.ensure_essential_apps_installed('TEST')
        self.assertFalse(self.fake.disabled)
        self.assertFalse(any(c[3] in ['install','install-multiple'] for c in self.fake.calls))

    def test_active_apps_are_verified_without_state_changes_or_restarts(self):
        V6.ensure_essential_apps_installed('TEST')
        self.assertFalse(any(c[3:6] == ['shell','pm','enable'] for c in self.fake.calls))

    def test_disabled_file_manager_activation_failure_blocks_completion(self):
        self.fake.disabled={'com.alphainventor.filemanager'}
        self.fake.reject_enable='com.alphainventor.filemanager'
        V6.ensure_essential_apps_installed('TEST')
        self.assertTrue(any('딥 슬립' in note for note in V6.POST_RUN_NOTICES))

    def test_filemanager_updates_only_when_older_and_never_uninstalls(self):
        self.fake.versions[V6.FILEMANAGER_PACKAGE] -= 1
        V6.ensure_essential_apps_installed('TEST')
        self.assertTrue(any(c[3] == 'install' and Path(c[-1]).name == 'filemanager.apk' for c in self.fake.calls))
        self.assertFalse(any('uninstall' in c for c in self.fake.calls))

    def test_newer_filemanager_is_not_downgraded(self):
        self.fake.versions[V6.FILEMANAGER_PACKAGE] += 100
        V6.ensure_essential_apps_installed('TEST')
        self.assertFalse(any(c[3] == 'install' and Path(c[-1]).name == 'filemanager.apk' for c in self.fake.calls))

    def test_updates_old_reset_app_without_uninstalling(self):
        self.fake.versions[V6.PHONE_APP_PACKAGE] -= 1
        V6.ensure_essential_apps_installed('TEST')
        installs = [c for c in self.fake.calls if c[3] == 'install']
        self.assertEqual(len(installs), 1)
        self.assertIn('-r', installs[0])
        self.assertEqual(Path(installs[0][-1]).name, 'galaxy-reset.apk')

    def test_never_downgrades_newer_phone_app(self):
        self.fake.versions[V6.PHONE_APP_PACKAGE] += 100
        V6.ensure_essential_apps_installed('TEST')
        self.assertFalse(any(c[3] == 'install' for c in self.fake.calls))

    def test_old_nmap_updates_complete_split_set(self):
        self.fake.versions[V6.NMAP_PACKAGE] = 5120400
        V6.ensure_essential_apps_installed('TEST')
        commands = [c for c in self.fake.calls if c[3] == 'install-multiple']
        self.assertEqual(len(commands), 1)
        self.assertEqual(commands[0][7:], V6.load_nmap_bundle()['apk_paths'])
        self.assertIn('-r', commands[0])

    def test_newer_nmap_is_preserved_and_checked_without_opening_app(self):
        self.fake.versions[V6.NMAP_PACKAGE] += 1
        V6.ensure_essential_apps_installed('TEST')
        self.assertFalse(any(c[3] == 'install-multiple' for c in self.fake.calls))
        self.assertTrue(any(c[-1] == V6.NMAP_PACKAGE and '-e' in c for c in self.fake.calls))
        self.assertFalse(any(any(x in c for x in ['resolve-activity', 'start', 'pidof', 'force-stop'])
                             and any(V6.NMAP_PACKAGE in x for x in c) for c in self.fake.calls))

    def test_nmap_still_disabled_after_enable_fails_preparation(self):
        self.fake.disabled.add(V6.NMAP_PACKAGE)
        self.fake.ignore_enable = V6.NMAP_PACKAGE
        with self.assertRaisesRegex(RuntimeError, '활성 상태 확인 실패'):
            V6.ensure_essential_apps_installed('TEST')
        self.assertFalse(V6.POST_RUN_NOTICES)

    def test_signature_failure_stops_setup_and_never_uninstalls(self):
        self.fake.versions[V6.PHONE_APP_PACKAGE] -= 1
        self.fake.install_failure = True
        with self.assertRaisesRegex(RuntimeError, 'UPDATE_INCOMPATIBLE'):
            V6.ensure_essential_apps_installed('TEST')
        self.assertFalse(any('uninstall' in c for c in self.fake.calls))
        self.assertFalse(any('settings' in c for c in self.fake.calls))

    def test_user_app_cleanup_preserves_reset_shizuku_and_browser(self):
        self.fake.installed |= {'com.customer.app', 'com.sec.android.app.sbrowser', 'com.sec.knox.kccagent'}
        V6.delete_user_installed_apps('TEST')
        removed = [c[-1] for c in self.fake.calls if 'uninstall' in c]
        self.assertEqual(removed, ['com.customer.app'])
        self.assertIn('com.sec.knox.kccagent',self.fake.installed)
        self.assertTrue(set(V6.HOME_APK_FILES) <= self.fake.installed)

    def test_knox_exception_is_exact_and_other_uninstall_failure_cannot_pass(self):
        self.fake.installed |= {'com.sec.knox.kccagent','com.sec.knox.kccagent.extra'}
        original=self.fake.run
        def run(command,**kwargs):
            if command[3:6] == ['shell','pm','uninstall']:
                self.assertEqual(command[-1],'com.sec.knox.kccagent.extra')
                return subprocess.CompletedProcess(command,1,'Failure [DELETE_FAILED_INTERNAL_ERROR]','')
            return original(command,**kwargs)
        with patch.object(V6,'run_command',side_effect=run):
            self.assertRaisesRegex(RuntimeError,'앱 삭제 실패',V6.delete_user_installed_apps,'TEST')

    def test_setup_requires_owner_profile_before_changing_settings(self):
        self.fake.user = '10'
        with self.assertRaisesRegex(RuntimeError, '사용자 0'):
            V6.prepare_wireless_reset('TEST')
        self.assertFalse(any('grant' in c or 'settings' in c for c in self.fake.calls))

    def test_setup_requires_android_11(self):
        self.fake.sdk = '29'
        with self.assertRaisesRegex(RuntimeError, 'Android 11'):
            V6.prepare_wireless_reset('TEST')
        self.assertFalse(any('grant' in c for c in self.fake.calls))

    def test_rejected_permission_is_not_reported_as_success(self):
        self.fake.grant_failure = True
        with self.assertRaisesRegex(RuntimeError, 'permission denied'):
            V6.prepare_wireless_reset('TEST')
        self.assertFalse(V6.POST_RUN_NOTICES)

    def test_wireless_disabled_does_not_claim_ready(self):
        self.fake.wireless = '0'
        with self.assertRaisesRegex(RuntimeError, '무선 디버깅 활성화 확인 실패'):
            V6.prepare_wireless_reset('TEST')
        self.assertFalse(V6.POST_RUN_NOTICES)

    def test_provisioning_keeps_existing_adb_authorizations_from_expiring(self):
        V6.prepare_wireless_reset('TEST')
        self.assertEqual('0', self.fake.auth_timeout)
        self.assertFalse(any('unpair' in c or 'clear' in c or 'uninstall' in c for c in self.fake.calls))

    def test_ignored_timeout_setting_does_not_claim_ready(self):
        self.fake.reject_timeout_change = True
        with self.assertRaisesRegex(RuntimeError, 'ADB 인증 자동 만료 해제 확인 실패'):
            V6.prepare_wireless_reset('TEST')
        self.assertFalse(V6.POST_RUN_NOTICES)

    def test_starter_uses_official_installed_binary_and_verifies_pid(self):
        self.fake.running = False
        V6.start_shizuku_from_pc('TEST')
        starts = [c[-1] for c in self.fake.calls if len(c) == 5 and 'libshizuku.so' in c[-1]]
        self.assertEqual(len(starts), 1)
        arguments = shlex.split(starts[0])
        self.assertTrue(arguments[0].endswith('/lib/arm64/libshizuku.so'))
        self.assertEqual(arguments[1], '--apk=' + arguments[0].split('/lib/')[0] + '/base.apk')
        self.assertTrue(self.fake.running)

    def test_initial_pairing_and_permission_notice_remains_truthful(self):
        V6.prepare_wireless_reset('TEST')
        self.assertIn('앱 전용 인증을 별도로 등록했습니다', V6.POST_RUN_NOTICES[-1])
        V6.phone_autostart.prepare.assert_called_once_with('TEST', V6._exec)
        self.assertFalse(any('pair' in c for c in self.fake.calls))
        for pkg in (V6.PHONE_APP_PACKAGE, V6.SHIZUKU_PACKAGE):
            self.assertTrue(any(pkg in c and 'android.permission.WRITE_SECURE_SETTINGS' in c for c in self.fake.calls))

    def test_bundle_tampering_is_detected_before_reset(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / 'phone-app'; root.mkdir()
            apps = []
            for pkg, name in V6.PHONE_APK_FILES.items():
                p = root / name
                with zipfile.ZipFile(p, 'w') as archive:
                    archive.writestr('AndroidManifest.xml', b'manifest')
                    archive.writestr('classes.dex', b'dex\n')
                apps.append({'package': pkg, 'file': name, 'versionCode': 1,
                             'sha256': hashlib.sha256(p.read_bytes()).hexdigest()})
            (root / 'bundle.json').write_text(json.dumps({'apps': apps}))
            with zipfile.ZipFile(root / 'galaxy-reset.apk', 'a') as archive:
                archive.writestr('changed', 'tampered')
            with patch.object(V6, 'resource_path', side_effect=lambda p: str(Path(temp) / p)):
                with self.assertRaisesRegex(RuntimeError, '해시 불일치'):
                    V6.load_phone_bundle(verify_hash=True)

    def test_missing_bundle_blocks_main_before_device_reset(self):
        with patch.object(V6, 'load_phone_bundle', side_effect=RuntimeError('missing APK')), patch.object(V6, 'wait_for_ready_devices') as wait:
            with self.assertRaisesRegex(RuntimeError, 'missing APK'):
                V6.main()
            wait.assert_not_called()

    def test_prepare_only_mode_never_enters_reset_pipeline(self):
        with patch('sys.argv', ['V6.py', '--prepare-phone-only', '--serial', 'TEST']), patch.object(V6, 'load_phone_bundle', return_value={V6.PHONE_APP_PACKAGE: {'versionName': '1.2.3'}}), patch.object(V6, 'ensure_essential_apps_installed') as install, patch.object(V6, 'build_pipeline') as pipeline, patch.object(V6, 'prepare_wireless_reset') as wireless:
            V6.prepare_phone_only_main()
            install.assert_called_once_with('TEST')
            pipeline.assert_not_called()
        self.assertEqual(V6.PIPELINE_STEP_COUNT, 19)


class PipelineResilienceTest(unittest.TestCase):
    def test_order_deletes_apps_first_and_verifies_before_recent_tasks(self):
        names = [name for name, _ in V6.build_pipeline('TEST', 'ko-KR', 'S25.png', 'S25')]
        self.assertEqual(len(names), 19)
        self.assertEqual(names[:3], ['사용자 설치 앱 삭제', '계정 삭제', '유지 앱 데이터 초기화'])
        self.assertLess(names.index('필수 앱 설치·버전 확인'), names.index('런처 초기화'))
        self.assertEqual(names[-2:], ['최종 검증', '최근 앱 목록 제거'])
        self.assertFalse(any('Galaxy Store' in name for name in names))

    def run_pipeline(self, steps):
        with patch.object(V6, 'PROGRESS', None), patch.object(V6, 'run_command', return_value=subprocess.CompletedProcess([], 0, '0', '')), patch.object(V6, 'configure_screen_timeout'), patch.object(V6, 'get_device_model', return_value='SM-S938N'), patch.object(V6, 'build_pipeline', return_value=steps), patch.object(V6, 'verify_non_samsung_accounts_removed'):
            V6.process_device('TEST', 'ko-KR')

    def test_ordinary_failure_does_not_skip_remaining_cleanup(self):
        completed = []
        def failed(): raise RuntimeError('data clear failed')
        with self.assertRaisesRegex(RuntimeError, 'data clear failed'):
            self.run_pipeline([('앱 데이터 정리', failed), ('나머지 정리', lambda: completed.append(True))])
        self.assertEqual(completed, [True])

    def test_restore_failure_blocks_further_cleanup(self):
        completed = []
        def failed(): raise V6.RestorationError('restore failed')
        with self.assertRaisesRegex(RuntimeError, 'restore failed'):
            self.run_pipeline([('앱 복구', failed), ('나머지 정리', lambda: completed.append(True))])
        self.assertEqual(completed, [])

    def test_wireless_failure_is_separate_and_recent_tasks_still_run(self):
        completed = []; V6.POST_RUN_NOTICES.clear()
        with patch.object(V6, 'prepare_wireless_reset', side_effect=RuntimeError('pairing failed')):
            self.run_pipeline([('최근 앱 목록 제거', lambda: completed.append(True))])
        self.assertEqual(completed, [True])
        self.assertTrue(any('초기화 결과와 별도' in n for n in V6.POST_RUN_NOTICES))


class FileManagerPreservationTest(unittest.TestCase):
    def test_direct_clear_never_touches_smb_app_data(self):
        with patch.object(V6, 'run_command') as execute:
            V6.clear_app_data('TEST', V6.FILEMANAGER_PACKAGE, '파일 관리자')
        execute.assert_not_called()

    def test_maintained_apps_clear_preserves_filemanager_but_clears_map(self):
        def run(command, **kwargs):
            if command[3:6] == ['shell', 'pm', 'list']:
                return subprocess.CompletedProcess(command, 0, 'package:' + command[-1] + '\n', '')
            return subprocess.CompletedProcess(command, 0, 'Success', '')
        with patch.object(V6, 'run_command', side_effect=run) as execute:
            V6.clear_google_apps_history('TEST')
        commands = [c.args[0] for c in execute.call_args_list]
        self.assertFalse(any(V6.FILEMANAGER_PACKAGE in c for c in commands))
        self.assertTrue(any(c[3:6] == ['shell', 'pm', 'clear'] and c[-1] == V6.NMAP_PACKAGE for c in commands))


class StorageVerificationTest(unittest.TestCase):
    @staticmethod
    def report(listing='', blocked=()):
        paths = listing.splitlines()
        files = [p for p in paths if p.strip() and not p.endswith('/.nomedia')
                 and not ('/.thumbnails/' in p and p.endswith('/.database_uuid'))]
        encode = lambda p: base64.b64encode(p.encode()).decode()
        return ('STORAGE_SCAN_V1\nFILES=%d\nMARKERS=%d\nERRORS=%d\n' % (len(files), len(paths)-len(files), len(blocked))
                + ''.join('BLOCKED=%s:AccessDeniedException\n' % encode(p) for p in blocked[:8])
                + ''.join('SAMPLE=%s\n' % encode(p) for p in files[:8]) + 'END_STORAGE_SCAN_V1\n')

    def wipe(self, listings, deletion_code=0, clear_failure=False, repair_failure=False):
        scans = iter(listings)
        def run(command, **kwargs):
            if 'com.forholiday.galaxyreset.StorageInspector' in command:
                value = next(scans)
                if isinstance(value, Exception): raise value
                if not value.startswith('STORAGE_SCAN_V1'): value = self.report(value)
                return subprocess.CompletedProcess(command, 2 if '\nERRORS=1\n' in value else 0, value, '')
            if command[3:6] == ['shell', 'pm', 'clear']:
                return subprocess.CompletedProcess(command, 1 if clear_failure else 0, 'Failed' if clear_failure else 'Success', '')
            if 'com.forholiday.galaxyreset.VideoStorageRepair' in command:
                return subprocess.CompletedProcess(command, 1 if repair_failure else 0,
                                                   'Unsupported' if repair_failure else 'REQUESTED:VIDEO_STORAGE_DIRECTORY_REPAIR', '')
            if 'rm' in command:
                return subprocess.CompletedProcess(command, deletion_code, '', 'Directory not empty' if deletion_code else '')
            return subprocess.CompletedProcess(command, 0, '', '')
        with patch.object(V6, 'run_command', side_effect=run) as execute, patch.object(V6.time, 'sleep'):
            try:
                V6.wipe_internal_storage('TEST')
            finally:
                self.commands = [c.args[0] for c in execute.call_args_list]
            return sum('rm' in c or 'com.forholiday.galaxyreset.StorageInspector' in c for c in self.commands)

    def test_rm_warning_does_not_override_verified_empty_storage(self):
        self.assertEqual(self.wipe([''], 1), 3)

    def test_remaining_file_gets_one_retry(self):
        self.assertEqual(self.wipe(['/storage/emulated/0/Download/customer.pdf\n', '']), 6)

    def test_persistent_file_stays_failure(self):
        with self.assertRaisesRegex(RuntimeError, '실제 잔여 파일'):
            self.wipe(['/storage/emulated/0/Download/customer.pdf\n'] * 2)

    def test_protected_folder_clear_is_followed_by_physical_reinspection(self):
        protected = self.report(blocked=('/storage/emulated/0/Android/data/com.samsung.android.video',))
        self.wipe([protected, ''])
        self.assertTrue(any(c[3:6] == ['shell', 'pm', 'clear'] and c[-1] == 'com.samsung.android.video' for c in self.commands))
        self.assertTrue(any('com.forholiday.galaxyreset.VideoStorageRepair' in c and c[-1] == 'data' for c in self.commands))

    def test_successful_clear_cannot_hide_unreadable_or_remaining_data(self):
        protected = self.report(blocked=('/storage/emulated/0/Android/data/com.samsung.android.video',))
        with self.assertRaisesRegex(RuntimeError, '조회·검증 불가'):
            self.wipe([protected, protected])
        with self.assertRaisesRegex(RuntimeError, '실제 잔여 파일'):
            self.wipe([protected, '/storage/emulated/0/Android/data/com.samsung.android.video/files/private.mp4\n'])
        with self.assertRaises(RuntimeError):
            self.wipe([protected], clear_failure=True)

    def test_other_protected_apps_are_not_cleared(self):
        protected = self.report(blocked=('/storage/emulated/0/Android/data/com.alphainventor.filemanager',))
        with self.assertRaisesRegex(RuntimeError, '조회·검증 불가'):
            self.wipe([protected, protected])
        self.assertFalse(any(c[3:6] == ['shell', 'pm', 'clear'] for c in self.commands))

    def test_incomplete_inspector_output_cannot_pass(self):
        with self.assertRaisesRegex(RuntimeError, '불완전'):
            self.wipe(['STORAGE_SCAN_V1\nFILES=0'])

    def test_unsupported_permission_repair_cannot_replace_actual_verification(self):
        protected = self.report(blocked=('/storage/emulated/0/Android/data/com.samsung.android.video',))
        self.wipe([protected, ''], repair_failure=True)
        with self.assertRaisesRegex(RuntimeError, '조회·검증 불가'):
            self.wipe([protected, protected], repair_failure=True)

    def test_unknown_inventory_and_timeout_never_count_as_success(self):
        with self.assertRaisesRegex(RuntimeError, '조회 실패'):
            self.wipe([RuntimeError('조회 실패')])
        with self.assertRaisesRegex(RuntimeError, '시간 초과'):
            self.wipe([], 124)


class CommandFailureReportingTest(unittest.TestCase):
    def test_security_error_is_not_replaced_with_timeout_after_retries(self):
        result = subprocess.CompletedProcess([], 255, '', 'SecurityException: Shell cannot change component state')
        with patch.object(V6, '_exec', return_value=result) as execute, patch.object(V6.time, 'sleep'):
            actual = V6.run_command(['adb', '-s', 'TEST', 'shell', 'pm', 'enable', 'example.app'], check=True)
        self.assertIs(actual, result)
        self.assertEqual(execute.call_count, 2)

    def test_real_timeout_is_still_reported_as_timeout(self):
        with patch.object(V6, '_exec', side_effect=subprocess.TimeoutExpired('adb', 15)), patch.object(V6, 'device_alive', return_value=True):
            actual = V6.run_command(['adb', '-s', 'TEST', 'shell', 'true'], timeout=15, retries=0)
        self.assertEqual(actual.returncode, -1)
        self.assertEqual(actual.stderr, 'TIMEOUT')


if __name__ == '__main__':
    unittest.main()
