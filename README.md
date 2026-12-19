# hub-view

업무 통합 런처의 보기 전용 페이지입니다. 메뉴 화면은 메뉴마다 AES-256-GCM 으로 잠겨 있어, 받은 링크(열쇠)나 비밀번호가 있어야 열립니다.
이 저장소에는 잠긴 파일을 만드는 틀만 있고, 내용은 없습니다.

- 처음 한 번 받은 링크로 열면 그 기기·브라우저에서는 다음부터 주소만으로 바로 열립니다.
- 원본 자료가 바뀌면 업무 런처(tools/hubview_notify.py, 올리기·10분 자동 받기 끝)가 `source.json` 을 고쳐 올리고, Actions(보기 페이지 만들기)가 바로 다시 만들어 올립니다. PC 가 꺼져 있을 때는 1시간마다 스스로 확인합니다.
- 볼 원본 경로는 `watch.json` 한 곳에 있습니다(런처와 Actions 가 같이 읽음). `source.json` 은 런처가 쓰는 파일이라 손으로 고치지 않습니다.
- 메뉴와 권한은 업무 런처 권한 관리를 그대로 따릅니다(관리자 전용·PC 프로그램 메뉴는 빠짐).

## 관리

- 비밀값(Settings → Secrets and variables → Actions): `SITE_PASSWORD`, `VIEWER_EMAIL`, `EXCLUDE_MENUS`(선택, 쉼표), `DATA_REPO`, `CODE_REPO`, `DATA_DEPLOY_KEY`, `CODE_DEPLOY_KEY`
- 비밀번호 바꾸기: `SITE_PASSWORD` 를 바꾼 뒤 Actions → 보기 페이지 만들기 → Run workflow. 예전 링크는 바로 막히고, 새 링크를 다시 보내야 합니다.
- 보는 사람 바꾸기: `VIEWER_EMAIL` 을 바꾼 뒤 Run workflow.
- 자동 확인이 멈췄을 때: 공개 저장소는 60일 동안 활동이 없으면 깃허브가 예약 실행을 멈춥니다. 런처가 자료 버전을 올리는 동안은 멈추지 않고, 런처가 오래 꺼져 멈추면 Actions → 보기 페이지 만들기 → 노란 알림의 Enable workflow 를 누르면 다시 돌아갑니다(빈 커밋 같은 자동 연장은 깃허브 이용약관상 하지 않습니다).
- 예약 실행은 깃허브 사정에 따라 몇 분 늦거나 건너뛸 수 있습니다. 건너뛰어도 다음 확인이 바뀐 것을 모두 반영합니다.
