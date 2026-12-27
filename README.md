# Mine Colab [Improved] — GitHub Codespaces + Playit.gg

Адаптация проекта [N-aksif-N/MineColab_Improved](https://github.com/N-aksif-N/MineColab_Improved)
для хостинга Minecraft-сервера в **GitHub Codespaces (Ubuntu x86_64)**.

Что изменилось по сравнению с оригиналом:

| Оригинал (Colab) | Адаптация (Codespaces) |
|---|---|
| `google.colab.drive.mount`, `/content/drive/MyDrive` | Постоянная локальная директория `./Minecraft-server` внутри `/workspaces` |
| `google.colab.output`, `google.colab.files`, `ipywidgets`/`jupyter_ui_poll` | Обычный Python `input()`, локальные файлы, Jupyter Lab |
| Жёстко заданные `-Xms8G -Xmx8G` | Выбор ОЗУ пользователем перед запуском (Streamlit, Notebook, CLI, `MINECRAFT_RAM_MB`) |
| Плагин `playit` из apt PPA + `/etc/playit` | Официальные x86_64 бинарники `playit-cli-linux-amd64` + `playit-linux-amd64` (`playitd`) без systemd, секрет и сокет в `./Minecraft-server/playit` |
| Colab-авторизация по `Sec-Websocket-Key` | Автоматический вход владельца в Streamlit (без регистрации и токена) |
| Streamlit-код с ошибками (`opem`, undefined `button`/`expander`/`divider`) | Те же страницы и меню, но исправленная и рабочая логика |

Исходный интерфейс сохранён: **Streamlit-панель** (порт `8501`) и **Jupyter Notebook** `MineColabImproved.ipynb` (порт `8888`).

---

## 1. Создание Codespace

1. Откройте эту ветку (`codespaces`) на GitHub → **Code → Codespaces → Create codespace on codespaces**.
2. Рекомендуемый тип машины: **4-core / 8 GB RAM** или больше (2-core / 4 GB хватит только для небольшого ванильного сервера с 1–2 ГБ heap).
3. При создании автоматически выполнится `.devcontainer/setup.sh`:
   - установит `openjdk-8/17/21-jre-headless` и Temurin JRE 25 (стандартные x86_64), `screen`, Python-зависимости;
   - создаст `./Minecraft-server` и скачает `playit-cli` / `playitd`;
   - запустит Streamlit и Jupyter в фоне (`postStartCommand` повторяет запуск UI при каждом старте Codespace).

### Порты (вкладка **Ports** в VS Code / Codespaces)

| Порт | Служба | Visibility |
|---|---|---|
| `8501` | Streamlit UI | Private (рекомендуется) |
| `8888` | Jupyter Lab | Private |
| `25565` | Локальный Minecraft-порт (для проверки; игроки подключаются через Playit.gg) | — |

Откройте `8501` в браузере — вход в панель выполняется автоматически (регистрация и токен не требуются).

### Как дать друзьям доступ к запуску сервера

Варианты по безопасности (от самого простого к самому «GitHub-ному»):

1. **Только игра (без доступа к панели)** — просто дайте адрес `analyzing-lanka.tun.ply.gg`. Порт `8501` остаётся Private, друзьям не нужны аккаунты GitHub.
2. **Друзья могут только запускать сервер (рекомендуется)**:
   - задайте две переменные окружения в Codespaces (**Settings → Secrets and variables → Codespaces → Variables**):
     - `STREAMLIT_ACCESS_PIN` — PIN для друзей (например `play2026`);
     - `STREAMLIT_OWNER_PIN` — ваш PIN владельца (например `owner2026`);
   - перезапустите Codespace (или UI: `./scripts/restart.sh --ui-only`);
   - **один раз** откройте Streamlit и введите PIN владельца — он сохранится в cookie вашего браузера на год, дальше вы входите в полную панель **без PIN, как сейчас**;
   - во вкладке **Ports** у порта `8501` смените Visibility на **Public**;
   - отправьте друзьям ссылку `https://congenial-journey-pjvg9659wj4626pr-8501.app.github.dev/` и **гостевой PIN**: они увидят только статус и кнопку **«▶ Запустить сервер»** (без Stop, Delete, настроек, терминала и доступа к Playit.gg).
   - при желании укажите в `Minecraft-server/serverconfig.txt` поле `"playit_address": "analyzing-lanka.tun.ply.gg"` — тогда гости увидят и адрес подключения.
3. **Доступ через аккаунты GitHub (VS Code Live Share)**:
   - GitHub не даёт «добавить пользователя в чужой Codespace» через Collaborators: при добавлении друга как collaborator репозитория он сможет создать **свой** Codespace (со своей копией `/workspaces`, без вашего мира).
   - Чтобы друг открыл именно **ваш** Codespace со всеми файлами и миром, используйте в VS Code расширение **Live Share** → **Share** → отправить ссылку; друг входит под своим GitHub-аккаунтом (можно сделать сессию read-only).
   - Альтернатива для полного контроля: дать другу **Write access** на форк репозитория (Settings → Collaborators) — тогда он сможет запускать/останавливать Codespace с GitHub и открывать терминал, но это даёт и права на код/коммиты.

---

## 2. Выбор объёма ОЗУ

По умолчанию безопасно выделяется ~50% памяти контейнера (обычно 2048 МБ при 4 ГБ или 4096 МБ при 8 ГБ). ОЗУ можно выбрать:

- в Streamlit: **Server → Выделение ОЗУ перед запуском** (или при создании/смене ПО);
- в Jupyter: ячейка **Start / Console** задаёт запрос перед запуском;
- в терминале: `./scripts/start-server.sh --ram 4096` (либо интерактивный запрос без аргумента);
- через переменную окружения: `export MINECRAFT_RAM_MB=4096` (имеет приоритет над конфигом).

Если выбранный объём близок ко всей памяти Codespace, появится предупреждение: Streamlit, Jupyter и `playitd` тоже требуют ОЗУ.

---

## 3. Настройка внешнего доступа через Playit.gg

`playit-cli` и `playitd` — официальные статические **x86_64** бинарники из
[playit-cloud/playit-agent](https://github.com/playit-cloud/playit-agent/releases).
Демон работает без systemd: сокет `./Minecraft-server/playit/playit.sock`, секрет `./Minecraft-server/playit/playit.toml`, лог `./Minecraft-server/logs/playit.log`.

### Вариант А — через Streamlit

На вкладке **Server** или **Playit.gg**:
1. **Получить ссылку привязки** → откройте `https://playit.gg/claim/...` в браузере и одобрите агент.
2. **Подтвердить привязку** → секрет сохранится в `./Minecraft-server/playit/playit.toml` и `serverconfig.txt`.
3. Откройте [дашборд Playit.gg](https://playit.gg/account/tunnels) → **Create tunnel** → **Minecraft Java (TCP)**, порт `127.0.0.1:25565`.
4. Скопируйте публичный адрес (например `xxx.joinmc.link`) и передайте игрокам.

### Вариант Б — через терминал

```bash
./scripts/playit.sh claim             # получить ссылку и код привязки
# откройте ссылку в браузере и подтвердите
./scripts/playit.sh exchange <code>   # сохранить секрет и перезапустить демона
./scripts/playit.sh status            # статус демона
./scripts/playit.sh logs              # лог
# если секрет уже есть на другом хосте:
./scripts/playit.sh import <secret_key>
```

Туннель создаётся один раз в дашборде playit.gg и сохраняется за агентом, поэтому адрес остаётся постоянным после перезапуска Codespace.

---

## 4. Запуск и управление сервером

**Через Streamlit (`8501`):** Create → указать имя, тип сервера, туннель `playit` и ОЗУ → вкладка **Server → ▶ Start**.

**Через терминал:**

```bash
./scripts/start-server.sh --ram 4096              # выбрать сервер интерактивно
./scripts/start-server.sh MyServer --ram 2048
./scripts/stop-server.sh                          # корректный /stop всех серверов
python3 -m core.cli console MyServer              # подключиться к консоли (screen -r)
./scripts/backup.sh MyServer                      # ZIP в ./Minecraft-server/backups/
```

**Через Jupyter (`8888`):** откройте `MineColabImproved.ipynb`, выполните **Set up** (первую ячейку), затем нужные ячейки по порядку: Create Server → Playit Options → Start / Console. Все ячейки используют то же ядро `core/` и ту же директорию данных, что и Streamlit.

---

## 5. Постоянство данных и выход Codespace из спящего режима

Все миры, `server.jar`, `server.properties`, `eula.txt`, `colabconfig.txt`, `serverconfig.txt`, `user.txt`, секрет playit и бэкапы находятся в **`./Minecraft-server`** (`/workspaces/<repo>/Minecraft-server`). Директория добавлена в `.gitignore`, чтобы миры случайно не попали в коммит.

- **Stop / Start Codespace**: `/workspaces` сохраняется, данные и секрет playit остаются на месте.
- **Rebuild / Delete Codespace**: данные могут быть потеряны — заранее скачайте бэкап из Streamlit (**Worlds → Create server ZIP backup**) или `./scripts/backup.sh`, либо закоммитьте только мелкие конфиги при необходимости.
- **После выхода из сна**: `postStartCommand` автоматически перезапускает Streamlit и Jupyter. Для полного быстрого перезапуска:

```bash
./scripts/restart.sh                 # UI + запущенные ранее серверы с сохранённым ОЗУ
./scripts/restart.sh --ui-only       # только Streamlit и Jupyter
./scripts/restart.sh --ram 4096      # UI + сервер с 4096 МБ ОЗУ
```

Проверка состояния: `python3 -m core.cli status`.

---

## 6. Устранение неполадок

- **Сервер не стартует / «UnsupportedClassVersionError»**: ядро автоматически ставит нужную Java (8 для ≤1.16, 17 для 1.17–1.20.4, 21 для 1.20.5–1.21.x, 25 / Temurin JRE x86_64 для 26.x+). Проверьте `python3 -m core.cli status`.
- **playit не подключается**: `./scripts/playit.sh status` и `./scripts/playit.sh logs`; убедитесь, что агент подтверждён в браузере и туннель в дашборде указывает на `127.0.0.1:25565`.
- **Не виден порт 8501/8888**: проверьте вкладку **Ports** в Codespaces (Forwarded Address) и оставьте Visibility = Private.
- **Ошибка 413 (`AxiosError`) при загрузке мира (ZIP)**: ответ возвращает прокси проброса портов GitHub Codespaces (`server: Kestrel`, лимит тела запроса ~20–30 МБ), до Streamlit файл не доходит. Поэтому лимит Streamlit выставлен в **20 МБ** (`.streamlit/config.toml`, `STREAMLIT_MAX_UPLOAD_MB`). Для больших архивов загрузите ZIP напрямую в папку `Minecraft-server` через **проводник VS Code** (перетащите файл в дерево файлов), остановите сервер и в Streamlit → **Worlds → «Импорт из файла внутри Codespace»** выберите этот ZIP (или выполните `python3 -m core.cli import-world Minecraft-server/my_world.zip`).
- **Игроки не видят сервер**: сервер должен быть запущен (`Online` в Streamlit) одновременно с `playitd`.
- **Мало памяти**: уменьшите heap в Streamlit / `--ram`, либо выберите более мощный тип машины Codespace.

Лицензия: GNU GPL v3 (см. `LICENSE`).
