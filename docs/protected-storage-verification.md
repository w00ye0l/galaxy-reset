# 보호 저장소 정리·검증

앱과 PC EXE의 내부 저장소 단계는 동일한 `storage_inspector.dex`로 파일 시스템을 직접 순회합니다.
파일 내용은 읽지 않으며, 미디어 목록에 등록되지 않은 파일과 숨김 파일도 검사합니다.

완료 조건은 실제 잔여 파일 0개, 조회·검증 실패 0건, 완전한 검사 결과와 정상 종료 코드입니다.
출력 잘림·시간 초과·불완전한 집계·읽지 못한 디렉터리는 완료가 아닙니다.
기존 시스템 표식(`.nomedia`, 썸네일 디렉터리의 `.database_uuid`)만 구분하고, 실제 썸네일 이미지는 잔여 파일로 셉니다.
파일·오류 총수와 각 최대 8개 경로 예시를 따로 기록하므로 긴 파일 목록 때문에 오류가 잘리는 것을 막습니다.

삼성 동영상 앱의 `Android/data` 또는 `Android/obb` 경로가 차단되면 해당 앱에만
`am force-stop --user 0`, `pm clear --user 0`을 요청합니다. 이어서 별도 `VideoStorageRepair`가
Android 저장소 관리자의 `fixupAppDir`로 해당 동영상 앱 경로의 소유권·그룹 복원을 요청합니다.
경로는 사용자 0의 해당 앱 `data`/`obb`에만 고정되어 있으며 다른 패키지나 임의 경로를 받지 않습니다.
그 뒤 기존 삭제 범위를 한 번 더 정리하고
검사 도구로 저장소 전체를 다시 순회합니다. `pm clear`의 `Success`만으로 통과하지 않습니다.
재검사에서도 경로를 읽지 못하거나 파일이 남으면 5단계는 실패로 유지됩니다.
실제 폴더를 읽지 못한 상태를 미디어 목록 0건으로 대체하거나 `find -prune`으로 제외하지 않습니다.
권한 복구 API의 요청 응답도 완료 증거가 아닙니다. 기기에서 API를 지원하지 않거나 요청이 거절되면
재검사의 실제 파일 수·조회 오류를 기준으로 판정하며, 확인되지 않은 경로가 있으면 실패합니다.

다른 패키지를 임의로 데이터 초기화하지 않습니다. 특히 삼성 계정·File Manager SMB 설정·초기화 앱·Shizuku는
보호 경로 복구를 이유로 지우지 않습니다. 알 수 없는 보호 경로는 원인을 포함해 검증 불가로 보고합니다.

현재 검사 결과는 삭제 시점의 검증입니다. 후속 단계가 배경 이미지를 복사하거나 시스템 앱이 새 캐시를 만드는 것은
삭제 당시 남은 데이터와 구분해야 합니다.

## 빌드·배포

검사기 소스는 `android/app/src/main/java/com/forholiday/galaxyreset/StorageInspector.java`입니다.
Java 17과 Android SDK 36 / Build Tools 36.1.0을 지정해 `python3 tools/build_storage_inspector.py`를 실행하면
공유 DEX를 재생성합니다. 이후 Android APK를 빌드하고 `tools/prepare_phone_bundle.py`로 PC 동봉 APK를 갱신합니다.
번들 검사는 APK에 들어간 검사기와 PC 동봉 검사기의 체크섬이 같아야 통과합니다.

## 검증

- Android: `./android/gradlew -p android :app:testDebugUnitTest :app:lintDebug :app:assembleDebug`
- PC: `python3 -m unittest -v test_storage_verification test_phone_setup.StorageVerificationTest`
- 전체 PC 흐름: `python3 test_simulation.py`

실기기에서 검사 도구만 실행하면 읽기 전용입니다. 파일·앱 데이터 삭제는 실제 초기화 단계를 실행할 때만 수행됩니다.
권한 복구는 별도 실행 클래스에서만 수행하며 읽기 전용 검사 진입점에는 포함되지 않습니다.
