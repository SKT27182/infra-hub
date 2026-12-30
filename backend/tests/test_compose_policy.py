"""Static policy checks for the Compose files (services, dev and prod)."""

import ipaddress
import re
from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
INFRA = REPO_ROOT / "infra"
SERVICES_FILE = INFRA / "compose.services.yaml"
DEV_FILE = INFRA / "compose.dev.yaml"
PROD_FILE = INFRA / "compose.prod.yaml"
HAPROXY_FILE = INFRA / "docker-socket-proxy.haproxy.cfg"
MAKEFILE = REPO_ROOT / "Makefile"
ENV_EXAMPLE = REPO_ROOT / ".env.example"

CORE = {"postgres", "redis", "mongodb", "qdrant", "rustfs", "neo4j", "opensearch"}
ADMIN = {"pgadmin", "redisinsight", "mongo-express", "opensearch-dashboards"}
PROD_ONLY = {"docker-socket-proxy", "bootstrap", "api", "web"}
PINNED = re.compile(r"^[\w./-]+:[\w.-]+@sha256:[0-9a-f]{64}$")
REQUIRED_SECRETS = (
    "POSTGRES_PASSWORD",
    "PGADMIN_PASSWORD",
    "REDIS_PASSWORD",
    "MONGO_PASSWORD",
    "QDRANT_API_KEY",
    "RUSTFS_SECRET_KEY",
    "NEO4J_PASSWORD",
)
FORBIDDEN_IN_API = ("INFRA_HUB_DB_MIGRATOR_PASSWORD", "INITIAL_ADMIN_PASSWORD")


def load(path: Path) -> dict[str, Any]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


def services(path: Path) -> dict[str, dict[str, Any]]:
    return dict(load(path).get("services", {}))


def image_ref(service: dict[str, Any]) -> str:
    """The image reference, unwrapping a `${VAR:-default}` override."""
    image = str(service["image"])
    match = re.fullmatch(r"\$\{[A-Z_]+:-(.+)\}", image)
    return match.group(1) if match else image


def published(service: dict[str, Any]) -> list[str]:
    return [str(port) for port in service.get("ports", [])]


def env_names(service: dict[str, Any]) -> set[str]:
    environment = service.get("environment", {})
    return set(environment) if isinstance(environment, dict) else set()


# --- shared services file ----------------------------------------------


def test_services_file_defines_exactly_the_data_services_and_admin_uis() -> None:
    names = set(services(SERVICES_FILE))
    assert names == CORE | ADMIN | {"data-init"}
    for name in ADMIN:
        assert services(SERVICES_FILE)[name]["profiles"] == ["admin"]
    for name in CORE:
        assert "profiles" not in services(SERVICES_FILE)[name]


def test_every_published_port_uses_the_loopback_bind_setting() -> None:
    all_ports = []
    for service in services(SERVICES_FILE).values():
        all_ports += published(service)
    assert len(all_ports) == 14
    for port in all_ports:
        assert port.startswith("${SERVICE_BIND_HOST:-127.0.0.1}:"), port
        assert re.search(r":\d+$", port), port  # container port is a constant


def test_images_are_pinned_by_tag_and_digest() -> None:
    for name, service in services(SERVICES_FILE).items():
        assert PINNED.match(image_ref(service)), name
    assert image_ref(services(SERVICES_FILE)["postgres"]).startswith("postgres:18.")


def test_restart_policy_healthchecks_and_secrets() -> None:
    text = SERVICES_FILE.read_text(encoding="utf-8")
    assert "restart: always" not in text
    for name, service in services(SERVICES_FILE).items():
        if name == "data-init":
            continue
        assert service["restart"] == "unless-stopped", name
        assert "test" in service["healthcheck"], name
        assert "entrypoint" not in service and "user" not in service, name
    for secret in REQUIRED_SECRETS:
        assert f"${{{secret}:?{secret} is required}}" in text
    assert "_INTERNAL_" not in text and "INFRA_PERSIST_DIR" not in text


def test_every_service_rotates_its_logs() -> None:
    rotation = {
        "driver": "json-file",
        "options": {"max-size": "10m", "max-file": "5"},
    }
    for path in (SERVICES_FILE, PROD_FILE):
        for name, service in services(path).items():
            assert service.get("logging") == rotation, name


def test_dependabot_never_proposes_major_data_service_upgrades() -> None:
    config = load(REPO_ROOT / ".github" / "dependabot.yml")
    compose = next(
        u for u in config["updates"] if u["package-ecosystem"] == "docker-compose"
    )
    ignored = {
        rule["dependency-name"]
        for rule in compose["ignore"]
        if rule["update-types"] == ["version-update:semver-major"]
    }
    images = {
        image_ref(services(SERVICES_FILE)[name]).split(":", 1)[0] for name in CORE
    }
    assert images <= ignored


def test_postgres_healthcheck_uses_tcp_and_pg18_volume_layout() -> None:
    postgres = services(SERVICES_FILE)["postgres"]
    assert "-h 127.0.0.1" in " ".join(postgres["healthcheck"]["test"])
    assert postgres["volumes"][0]["target"] == "/var/lib/postgresql"


DATA_MOUNTS = {
    "postgres": {"postgres": "/var/lib/postgresql"},
    "redis": {"redis": "/data"},
    "mongodb": {"mongodb": "/data/db", "mongodb-configdb": "/data/configdb"},
    "qdrant": {"qdrant": "/qdrant/storage", "qdrant-snapshots": "/qdrant/snapshots"},
    "rustfs": {"rustfs": "/data", "rustfs-logs": "/logs"},
    "neo4j": {"neo4j": "/data", "neo4j-logs": "/logs"},
    "opensearch": {"opensearch": "/usr/share/opensearch/data"},
    "pgadmin": {"pgadmin": "/var/lib/pgadmin"},
    "redisinsight": {"redisinsight": "/data"},
}


def test_persistence_uses_only_long_bind_mounts_under_data_dir() -> None:
    for path in (SERVICES_FILE, DEV_FILE, PROD_FILE):
        assert "volumes" not in load(path)
    shared = services(SERVICES_FILE)
    for name, folders in DATA_MOUNTS.items():
        mounts = shared[name]["volumes"]
        assert mounts == [
            {
                "type": "bind",
                "source": "${DATA_DIR:-../data}/" + folder,
                "target": target,
                "bind": {"create_host_path": False},
            }
            for folder, target in folders.items()
        ]
        assert shared[name]["depends_on"]["data-init"] == {
            "condition": "service_completed_successfully"
        }
    assert {name for name, service in shared.items() if service.get("volumes")} == set(
        DATA_MOUNTS
    ) | {"data-init"}


def test_data_init_is_pinned_isolated_and_prepares_exactly_the_reset_folders() -> None:
    init = services(SERVICES_FILE)["data-init"]
    assert PINNED.match(init["image"])
    assert init["user"] == "0:0"
    assert init["restart"] == "no"
    assert init["network_mode"] == "none"
    assert init["cap_drop"] == ["ALL"]
    assert set(init["cap_add"]) == {"CHOWN", "FOWNER", "DAC_OVERRIDE"}
    assert init["read_only"] is True
    assert init["security_opt"] == ["no-new-privileges:true"]
    assert init["volumes"] == [
        {
            "type": "bind",
            "source": "${DATA_DIR:-../data}",
            "target": "/data",
            "bind": {"create_host_path": False},
        }
    ]
    script = init["entrypoint"][3]
    table = script.split("done <<'DIRECTORIES'\n", 1)[1].split("DIRECTORIES", 1)[0]
    rows = [row.split() for row in table.splitlines()]
    assert {row[0] for row in rows} == {
        folder for folders in DATA_MOUNTS.values() for folder in folders
    }
    assert all(row[3] in {"0700", "0750"} for row in rows)
    assert 'rm -rf -- "$$path"' in script
    assert '[ ! -L "$$path" ]' in script
    makefile = MAKEFILE.read_text()
    reset = makefile.split("reset: ##", 1)[1].split("# --- accounts", 1)[0]
    assert "--volumes" not in reset
    assert "run --rm --no-deps data-init reset" in reset
    assert reset.index("CONFIRM") < reset.index("$(DEVCTL) stop")


def test_object_storage_is_rustfs_with_console_and_loopback_ports() -> None:
    text = SERVICES_FILE.read_text(encoding="utf-8")
    assert "minio" not in text.lower() and "FROZEN" not in text
    rustfs = services(SERVICES_FILE)["rustfs"]
    assert rustfs["container_name"] == "infra-rustfs"
    assert rustfs["environment"]["RUSTFS_CONSOLE_ENABLE"] == "true"
    assert rustfs["volumes"][0]["target"] == "/data"
    assert "/health" in " ".join(rustfs["healthcheck"]["test"])
    assert published(rustfs) == [
        "${SERVICE_BIND_HOST:-127.0.0.1}:${RUSTFS_API_PORT:-9000}:9000",
        "${SERVICE_BIND_HOST:-127.0.0.1}:${RUSTFS_CONSOLE_PORT:-9001}:9001",
    ]


def test_every_compose_variable_is_in_the_env_template() -> None:
    template = ENV_EXAMPLE.read_text(encoding="utf-8")
    keys = set(re.findall(r"^([A-Z][A-Z0-9_]*)=", template, flags=re.M))
    for path in (SERVICES_FILE, PROD_FILE):
        code = "\n".join(
            line
            for line in path.read_text("utf-8").splitlines()
            if not line.lstrip().startswith("#")
        )
        used = set(re.findall(r"\$\{([A-Z][A-Z0-9_]*)[}:]", code))
        assert used <= keys, used - keys
    assert "PROD_WEB_PORT" in keys


def test_admin_services_are_created_stopped_by_the_makefile() -> None:
    makefile = MAKEFILE.read_text(encoding="utf-8")
    assert "--profile admin create $(ADMIN_SERVICES)" in makefile
    assert "up -d --wait --wait-timeout 300 $(CORE_SERVICES)" in makefile


def _parse_makefile_targets(text: str) -> dict[str, tuple[list[str], list[str]]]:
    targets: dict[str, tuple[list[str], list[str]]] = {}
    current: str | None = None
    for line in text.splitlines():
        if line.startswith("\t") and current is not None:
            targets[current][1].append(line.lstrip("\t"))
            continue
        current = None
        match = re.match(r"^([A-Za-z0-9_-]+):\s*([^#]*)", line)
        if match:
            name = match.group(1)
            prereqs = match.group(2).split()
            targets[name] = (prereqs, [])
            current = name
    return targets


def _expand_recipes(
    target: str, targets: dict[str, tuple[list[str], list[str]]]
) -> list[str]:
    prereqs, recipe = targets[target]
    commands: list[str] = []
    for prereq in prereqs:
        if prereq in targets:
            commands.extend(_expand_recipes(prereq, targets))
    commands.extend(recipe)
    return commands


def test_up_and_prod_up_initialize_data_dirs_before_creating_containers() -> None:
    """data-init init must run before compose creates any bind-mounted containers."""
    targets = _parse_makefile_targets(MAKEFILE.read_text(encoding="utf-8"))
    for target, compose_macro in (
        ("up", "$(COMPOSE_DEV)"),
        ("prod-up", "$(COMPOSE_PROD)"),
    ):
        commands = _expand_recipes(target, targets)
        init_cmd = f"{compose_macro} run --rm --no-deps data-init init"
        assert init_cmd in commands, target
        init_index = commands.index(init_cmd)
        create_or_up = [
            idx
            for idx, cmd in enumerate(commands)
            if compose_macro in cmd and re.search(r"\b(up|create)\b", cmd) is not None
        ]
        assert create_or_up, target
        assert all(init_index < idx for idx in create_or_up), (target, commands)


# --- dev file ----------------------------------------------------------


def test_dev_file_only_includes_the_services_file() -> None:
    dev = load(DEV_FILE)
    assert dev["name"] == "infra-hub"
    assert dev["include"] == ["compose.services.yaml"]
    assert set(dev) == {"name", "include"}


# --- prod file ---------------------------------------------------------


def test_prod_adds_exactly_proxy_bootstrap_api_and_web() -> None:
    prod = load(PROD_FILE)
    assert prod["name"] == "infra-hub"
    assert prod["include"] == ["compose.services.yaml"]
    assert set(services(PROD_FILE)) == PROD_ONLY


def test_only_web_publishes_a_port_among_prod_services() -> None:
    prod = services(PROD_FILE)
    for name in PROD_ONLY - {"web"}:
        assert not prod[name].get("ports"), name
    assert published(prod["web"]) == [
        "${SERVICE_BIND_HOST:-127.0.0.1}:${PROD_WEB_PORT:-8080}:8080"
    ]


def test_socket_proxy_is_read_only_locked_down_and_isolated() -> None:
    proxy = services(PROD_FILE)["docker-socket-proxy"]
    assert PINNED.match(image_ref(proxy))
    assert proxy["environment"]["POST"] == "0"
    assert proxy["volumes"] == ["/var/run/docker.sock:/var/run/docker.sock:ro"]
    assert proxy["networks"] == ["proxy-net"]
    for flag in ("CONTAINERS", "ALLOW_START", "ALLOW_STOP", "ALLOW_RESTARTS"):
        assert proxy["environment"][flag] == "1"
    for flag in ("EXEC", "IMAGES", "NETWORKS", "VOLUMES", "SYSTEM", "BUILD", "INFO"):
        assert proxy["environment"][flag] == "0"
    networks = load(PROD_FILE)["networks"]
    assert networks["proxy-net"]["internal"] is True
    assert networks["web-net"]["internal"] is True


def test_haproxy_allow_list_is_default_deny_and_forbids_create_and_exec() -> None:
    text = HAPROXY_FILE.read_text(encoding="utf-8")
    rules = [line.strip() for line in text.splitlines() if "http-request" in line]
    assert rules[-1] == "http-request deny"
    allows = [rule for rule in rules if rule.startswith("http-request allow")]
    assert len(allows) == 5
    assert all(
        "if read_method" in a or "if write_method path_action" in a for a in allows
    )
    assert "(start|stop|restart)" in text
    for forbidden in ("create", "exec", "delete", "kill", "update", "prune"):
        assert not re.search(rf"^\s*acl .*\b{forbidden}\b", text, flags=re.M), forbidden


def test_bind_mounts_are_limited_to_the_proxy_socket() -> None:
    for name, service in services(PROD_FILE).items():
        for mount in service.get("volumes", []):
            if name == "docker-socket-proxy":
                assert str(mount).endswith(":ro")
            else:
                raise AssertionError(f"{name} must not bind-mount {mount}")


def test_api_has_explicit_env_without_migrator_or_initial_admin_secrets() -> None:
    api = services(PROD_FILE)["api"]
    assert "env_file" not in api
    names = env_names(api)
    for forbidden in FORBIDDEN_IN_API:
        assert forbidden not in names
    assert {"JWT_SECRET", "INFRA_HUB_DB_APP_PASSWORD", "DOCKER_HOST"} <= names
    assert api["environment"]["ENVIRONMENT"] == "production"
    assert api["environment"]["SERVICE_NETWORK"] == "compose"
    assert api["environment"]["API_HOST"] == "0.0.0.0"
    assert api["environment"]["DOCKER_HOST"] == "tcp://docker-socket-proxy:2375"
    command = api["command"]
    assert "--no-access-log" in command and "--forwarded-allow-ips=*" not in command
    web_ip = "${WEB_NET_WEB_IP:-172.31.250.2}"
    assert f"--forwarded-allow-ips={web_ip}" in command
    assert [c for c in command if "forwarded-allow-ips" in str(c)] == [
        f"--forwarded-allow-ips={web_ip}"
    ]
    web_net = services(PROD_FILE)["web"]["networks"]["web-net"]
    assert web_net["ipv4_address"] == web_ip
    subnet = load(PROD_FILE)["networks"]["web-net"]["ipam"]["config"][0]["subnet"]
    assert subnet == "${WEB_NET_SUBNET:-172.31.250.0/29}"
    ipam = load(PROD_FILE)["networks"]["web-net"]["ipam"]["config"][0]
    assert ipam["ip_range"] == "${WEB_NET_DYNAMIC_RANGE:-172.31.250.4/30}"
    web_address = ipaddress.ip_address("172.31.250.2")
    assert web_address in ipaddress.ip_network("172.31.250.0/29")
    assert web_address not in ipaddress.ip_network("172.31.250.4/30")
    env_text = ENV_EXAMPLE.read_text(encoding="utf-8")
    assert "WEB_NET_SUBNET=172.31.250.0/29" in env_text
    assert "WEB_NET_WEB_IP=172.31.250.2" in env_text
    assert "WEB_NET_DYNAMIC_RANGE=172.31.250.4/30" in env_text
    assert "--workers" not in command and "--reload" not in command
    assert "web-net" in api["networks"] and "infra-network" in api["networks"]
    text = PROD_FILE.read_text(encoding="utf-8")
    assert "INITIAL_ADMIN_PASSWORD" in text  # bootstrap still gets it
    bootstrap = services(PROD_FILE)["bootstrap"]
    assert {"INFRA_HUB_DB_MIGRATOR_PASSWORD", "INITIAL_ADMIN_PASSWORD"} <= env_names(
        bootstrap
    )
    assert "web-net" not in bootstrap["networks"]


def test_prod_healthchecks_and_dependency_conditions() -> None:
    prod = services(PROD_FILE)
    for name in PROD_ONLY - {"bootstrap"}:
        assert "test" in prod[name]["healthcheck"], name
    assert "healthcheck" not in prod["bootstrap"]
    assert prod["bootstrap"]["restart"] == "no"
    assert prod["bootstrap"]["command"] == ["python", "-m", "app.cli", "bootstrap"]
    assert prod["bootstrap"]["depends_on"] == {
        "postgres": {"condition": "service_healthy"}
    }
    assert prod["api"]["depends_on"] == {
        "bootstrap": {"condition": "service_completed_successfully"},
        "postgres": {"condition": "service_healthy"},
        "docker-socket-proxy": {"condition": "service_started"},
    }
    assert prod["web"]["depends_on"] == {"api": {"condition": "service_healthy"}}
    assert "/api/v2/health/ready" in " ".join(prod["api"]["healthcheck"]["test"])
    for name in ("bootstrap", "api"):
        assert prod[name]["read_only"] is True
        assert prod[name]["cap_drop"] == ["ALL"]


def test_prod_images_use_the_dockerfiles() -> None:
    prod = services(PROD_FILE)
    assert prod["api"]["build"]["dockerfile"] == "../infra/backend.Dockerfile"
    assert prod["web"]["build"]["dockerfile"] == "../infra/frontend.Dockerfile"
    for dockerfile in ("backend.Dockerfile", "frontend.Dockerfile"):
        text = (INFRA / dockerfile).read_text(encoding="utf-8")
        for line in text.splitlines():
            if (
                line.startswith("FROM ")
                and " AS " in line
                and "build" not in line.split()[1]
            ):
                assert "@sha256:" in line, line
        assert "@sha256:" in text
    backend = (INFRA / "backend.Dockerfile").read_text(encoding="utf-8")
    assert "USER 10001:10001" in backend and "--no-dev --no-editable" in backend
    frontend = (INFRA / "frontend.Dockerfile").read_text(encoding="utf-8")
    assert "pnpm@12.26.0" in frontend and "--frozen-lockfile" in frontend


def test_caddy_uses_untrusted_forwarding_defaults_and_security_headers() -> None:
    """The private HTTP proxy must preserve the API path and reject spoofed IPs."""
    conf = (INFRA / "Caddyfile").read_text(encoding="utf-8")
    code = "\n".join(
        line for line in conf.splitlines() if not line.lstrip().startswith("#")
    )
    for expected in ("admin off", "auto_https off", "persist_config off", ":8080 {"):
        assert expected in code
    assert "trusted_proxies" not in code
    # With no trusted proxies, reverse_proxy replaces forwarding headers itself.
    assert "header_up X-Forwarded" not in code
    assert "reverse_proxy api:8888" in code
    assert "handle /api/*" in code and "handle_path" not in code
    assert "max_size 1MiB" in code and "-Server" in code
    assert "header_up X-Request-ID {request_id}" in code
    assert '"" {http.request.uuid}' in code
    assert "default {http.request.header.X-Request-ID}" in code
    for expected in (
        "dial_timeout 10s",
        "response_header_timeout 90s",
        "read_timeout 90s",
        "write_timeout 60s",
        "flush_interval -1",
        "minimum_length 1024",
        "encode gzip",
    ):
        assert expected in code
    csp = (
        "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
        "script-src 'self'; connect-src 'self'; frame-ancestors 'none'; "
        "base-uri 'self'; form-action 'self'"
    )
    for expected in (
        "X-Content-Type-Options nosniff",
        "Referrer-Policy no-referrer",
        "X-Frame-Options DENY",
        f'Content-Security-Policy "{csp}"',
    ):
        assert expected in code
    assert code.count("import response_headers") == 2  # normal and error routes
    assert "handle_errors {" in code


def test_caddy_health_spa_assets_and_access_logging() -> None:
    """Health probes stay out of stdout logs and missing assets never use the SPA."""
    conf = (INFRA / "Caddyfile").read_text(encoding="utf-8")
    for expected in (
        "method GET",
        "path /healthz",
        'respond "ok\n" 200',
        'header Content-Type "text/plain; charset=utf-8"',
        "log_skip /healthz",
        "output stdout",
        "format json",
        "header /api/* >Cache-Control no-store",
        'header /assets/* >Cache-Control "public, max-age=31536000, immutable"',
        "header @spa >Cache-Control no-cache",
        "try_files {path} /index.html",
    ):
        assert expected in conf
    assert re.search(r"handle /assets/\*\s*\{\s*file_server\s*\}", conf)


def test_web_is_non_root_read_only_and_drops_capabilities() -> None:
    """Caddy needs only a writable temporary directory and an unprivileged port."""
    web = services(PROD_FILE)["web"]
    assert web["user"] == "10001:10001"
    assert web["read_only"] is True
    assert web["cap_drop"] == ["ALL"]
    assert web["security_opt"] == ["no-new-privileges:true"]
    assert web["tmpfs"] == ["/tmp:uid=10001,gid=10001,mode=0700"]
    assert web["healthcheck"]["test"] == [
        "CMD",
        "wget",
        "-q",
        "-O",
        "/dev/null",
        "http://127.0.0.1:8080/healthz",
    ]
    dockerfile = (INFRA / "frontend.Dockerfile").read_text(encoding="utf-8")
    runtime = dockerfile.split(" AS runtime", 1)[1]
    assert re.search(r"FROM caddy:2\.\d+\.\d+-alpine@sha256:[0-9a-f]{64}", dockerfile)
    assert "USER 10001:10001" in runtime
    assert "setcap -r /usr/bin/caddy" in runtime
    assert "XDG_DATA_HOME=/tmp/caddy/data XDG_CONFIG_HOME=/tmp/caddy/config" in runtime
    assert "COPY --from=infra Caddyfile /etc/caddy/Caddyfile" in runtime
    assert "COPY --from=build /app/dist /srv" in runtime


def test_dockerignore_files_exclude_secrets_and_caches() -> None:
    for context in ("backend", "frontend"):
        lines = (REPO_ROOT / context / ".dockerignore").read_text("utf-8").splitlines()
        assert "data/" in lines
        assert ".env" in lines and ".env.*" in lines
        assert any(line.startswith("!.env.example") for line in lines)


def test_build_contexts_do_not_include_repo_root_data() -> None:
    """Root data must stay outside every Docker build context."""
    for service in services(PROD_FILE).values():
        build = service.get("build")
        if build is None:
            continue
        contexts = [build["context"], *build.get("additional_contexts", {}).values()]
        for context in contexts:
            path = (INFRA / context).resolve()
            assert path in {
                REPO_ROOT / name for name in ("backend", "frontend", "infra")
            }
