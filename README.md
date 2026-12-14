# Game Server Hub

Pelican Panel을 이용해 Minecraft, Palworld, Factorio 등의 전용 서버를
한 화면에서 관리하기 위한 로컬 구성입니다.

- 관리 화면: <http://192.168.0.3:8090>
- 패널 포트: `8090`
- Wings API 포트: `8080`
- Wings SFTP 포트: `2022`
- Minecraft 기본 포트: `25565`
- 관리자 사용자: `eruin`
- 관리자 비밀번호 보관: Panel 데이터베이스가 로그인 정보를 관리합니다. 소유자용 보관 값은 아래 이관 절차를 참고하세요.

## 호스트에서 한 번만 할 일

기존 설치를 위한 구성입니다. `.env`를 먼저 준비해야 시작할 수 있습니다.
실제 비밀번호 이관은 소유자가 호스트에서 직접 해야 합니다.

```bash
cd /home/eruin/project/game-server-hub
umask 077
if [ ! -e .env ]; then cp .env.example .env; fi
chmod 600 .env
```

1. 편집기로 `admin-password.txt`의 실제 값을 `.env`의 `ADMIN_PASSWORD`에
   직접 옮깁니다. 값을 명령줄, 로그, 이슈에 붙여 넣지 마세요. 작은따옴표로
   감싸면 `$`, `#`, 공백을 보존할 수 있고, 값 안의 작은따옴표는 `\'`로
   표기합니다. `.env`는 셸 스크립트가 아니므로 `source`하지 마세요.
2. `.env`는 Git에서 제외되며 컨테이너에 마운트하거나 `env_file`로 전달하지
   않습니다. `ADMIN_PASSWORD`는 소유자용 보관 값일 뿐입니다. 실제 로그인
   정보는 Panel 데이터베이스에 있으므로 이 값을 수정해도 계정 생성이나
   비밀번호 초기화가 되지 않습니다. 로그인 후 Panel에서 비밀번호를 변경하고
   보관 값도 갱신하세요. 비밀번호 관리자로 옮겼다면 보관 값은 비워도 됩니다.
3. 로그인과 새 보관 위치를 확인한 뒤 기존 `admin-password.txt`를 삭제합니다.
   Git에서 이미 추적 중이라면 `git rm --cached --ignore-unmatch -- admin-password.txt`로
   추적도 중단하세요. `.gitignore`는 기존 추적/이력을 지우지 않습니다.
   이력이나 공유본에 노출됐다면 실제 비밀번호를 교체해야 합니다.
4. `.env`의 `PANEL_IMAGE`, `WINGS_IMAGE` 주석을 해제하고 검토한 이미지의
   `ghcr.io/pelican/...@sha256:...` 참조를 입력합니다. 새 버전을 임의로 고르기
   전에 기존 컨테이너가 사용한 이미지의 digest를 아래 명령으로 확인할 수
   있습니다. 컨테이너가 중지 상태여도 조회할 수 있습니다. 결과가 비어 있거나
   컨테이너가 없다면 호환되는 릴리스의 digest를 별도로 확인해야 합니다.

   ```bash
   docker image inspect "$(docker inspect --format '{{.Image}}' pelican-panel)" --format '{{json .RepoDigests}}'
   docker image inspect "$(docker inspect --format '{{.Image}}' pelican-wings)" --format '{{json .RepoDigests}}'
   ```

   이 변경은 기존 `latest` 대신 명시적인 이미지 참조를 요구합니다. Compose가
   digest 형식 자체를 강제하지는 않으므로 태그 대신 digest를 선택하세요.
5. `BIND_IP`와 `APP_URL`을 실제 호스트에 맞게 함께 설정합니다. 예제는 기존
   LAN 주소를 유지합니다. `0.0.0.0`은 모든 인터페이스에 노출하므로 피하세요.
   Wings 설정의 Panel URL과 노드 주소도 일치해야 합니다. 루프백 주소로
   바꾸면 원격 브라우저와 Wings 컨테이너에서의 접근 경로도 별도로 구성해야 합니다.

`.env`는 암호화된 저장소가 아니라 권한 `600`인 평문 파일입니다. 백업에도
같은 접근 제한을 적용하세요. `docker compose config --environment`는 이 파일의
값을 출력할 수 있으므로 결과를 공유하지 마세요. Panel이 관리자 비밀번호를
파일에서 읽는다고 확인된 인터페이스가 없어 Docker secret을 연결하지 않았습니다.

## 패널 관리

```bash
cd /home/eruin/project/game-server-hub
docker compose config --quiet
docker compose up -d
docker compose ps
docker compose logs -f panel

# 중지 / 재시작
docker compose stop
docker compose start

# 컨테이너와 네트워크 제거 (이름 있는 볼륨은 유지)
docker compose down
```

`docker compose down -v`는 Panel 데이터 볼륨도 삭제하므로 사용하지 마세요.
업데이트 전에는 Panel 데이터/로그 볼륨, `/etc/pelican`과 게임 데이터를
백업하고 복구 방법을 확인하세요. `.env`의 두 digest를 호환되는 버전으로
검토/변경한 뒤 `docker compose pull`과 `docker compose up -d`를 실행합니다.
digest가 같으면 `pull`만으로 버전이 바뀌지 않습니다. DB 마이그레이션 때문에
이미지만 이전 버전으로 돌리는 것이 안전한 복구를 보장하지는 않습니다.

## 접근 권한과 네트워크

Panel HTTP(`8090`), Wings API(`8080`), SFTP(`2022`)만 지정한 LAN 주소에
공개합니다. 게임 포트(예: `25565`)는 이 Compose가 아니라 Wings의 서버
할당/게임 컨테이너 설정에서 관리합니다. HTTP에는 TLS가 없으므로 신뢰하는
LAN에서만 사용하고, 외부 접근 전에는 Panel/Wings의 HTTPS와 Docker 포트에도
적용되는 호스트 방화벽 정책을 구성하세요.

Wings는 게임 컨테이너 관리를 위해 Docker 소켓에 접근하므로 사실상 호스트
관리자 수준의 권한을 가집니다. 소켓을 `:ro`로 마운트해도 Docker API의 쓰기
요청을 막지 못합니다. 이 구성은 `privileged`나 호스트 네트워크를 사용하지
않습니다. 컨테이너 로그 경로와 CA 인증서는 읽기 전용입니다. 나머지 Wings
경로는 기존 설정/저장 경로 호환성을 위해 유지하며 호스트에서 권한을 확인해야 합니다.

게임 서버 데이터는 Pelican Wings가 `/srv/storage/pelican/volumes` 아래에서
관리합니다. Panel과 Wings는 모두 Docker Compose의 `restart: unless-stopped`
정책으로 재부팅 뒤 자동 시작합니다.

GUI에서 만든 서버 백업과 아카이브는 각각 아래에 영구 보관됩니다.

```text
/srv/storage/pelican/backups
/srv/storage/pelican/archives
```

기존 Paper 서버의 이관 전 백업은 다음 위치에 있습니다.

```text
/srv/storage/minecraft/migrations/paper-pre-pelican-2026-09-03.tar.gz
```

게임 서버를 모두 정지한 동안에는 현재 Pelican 구성을 별도 디스크에 저장할 수 있습니다.
Panel과 Wings는 실행 상태로 두고, 백업이 끝날 때까지 게임 서버의 시작과 Panel 설정 변경을
보류합니다. 대상은 게임 데이터와 별도 파일시스템에 있는 소유자 전용 디렉터리입니다.

```bash
install -d -m 700 /srv/backup/eruin-archives/pelican-backups
bash tools/backup-pelican.sh /srv/backup/eruin-archives/pelican-backups
```

스냅숏에는 게임 데이터, Panel의 일관된 SQLite 복사본과 환경 설정·첨부 자산·플러그인,
Wings 설정, 이미지 ID, `SHA256SUMS`가 들어 있습니다. 스냅숏에는 인증 정보도 들어 있으므로
디렉터리 접근을 제한합니다. 배포 전 별도 복구 환경에서 `sha256sum -c SHA256SUMS`로
파일을 확인하고 게임 서버가 월드를 읽는지 확인합니다.

2026-11-18 백업을 네트워크 차단 컨테이너에 복원했습니다. Panel은 `/up`에 응답했고
SQLite 서버 3건을 정상적으로 읽었습니다. Minecraft 두 대는 월드를 로딩하고 종료 시
저장했으며, Palworld는 기존 저장 월드를 선택한 상태에서 게임 포트를 열었습니다.

`pelican-weekly-backup.timer`는 일요일 06:30에 별도 `weekly` 디렉터리로
백업합니다. 새 백업이 성공하면 이 디렉터리의 최근 4개를 남깁니다.
게임 서버가 실행 중이거나 백업 디스크가 마운트되지 않았으면 그 회차는 진행하지
않습니다. 위에서 수동으로 만든 스냅숏은 별도로 보관합니다.

## 로컬 구성 검사

Python 3와 Docker Compose v2가 필요합니다. 데몬, 실제 계정, 네트워크 연결은
사용하지 않으며 테스트는 임시 파일의 가짜 값만 읽습니다.

```bash
python3 -m unittest discover -s tests -v
# 독립 실행형 Compose 바이너리를 사용하는 경우:
COMPOSE_BIN=/path/to/docker-compose python3 -m unittest discover -s tests -v
```

## 코드 Antislop 검사

Python 3 표준 라이브러리만 사용합니다. 프로젝트 루트에서 실행하세요.

```bash
python3 tools/antislop.py .
python3 tools/antislop.py . --json
python3 -m unittest discover -s tests -v
```

`tools/antislop_rules.json`에서 패턴, 심각도, 제외 경로를 조정할 수 있습니다.
YAML/Compose, 셸, Python을 검사하며 Markdown 문서, 테스트 픽스처, 생성 코드와
외부 코드는 기본적으로 제외합니다. 의도적인 패턴에는 같은 줄 또는 바로 앞
주석에 `antislop: ignore -- 이유`를 적습니다. 비밀값 의심 항목은 값 대신 종류만
출력합니다. 종료 코드는 오류 없음 `0` (경고만 있는 경우 포함), 오류 발견 `1`,
검사/설정 실패 `2`입니다.
