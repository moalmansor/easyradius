"""Settings of this server. They come from environment files that only root can change."""

import os
from dataclasses import dataclass
from functools import cache
from pathlib import Path


@dataclass(frozen=True)
class Config:
    database_url: str
    owner_database_url: str
    backup_database_url: str
    radius_database_url: str
    state_dir: Path  # keys, configuration versions, web certificate
    agent_socket: Path
    radius_host: str
    self_network: str  # where our own test logins come from
    proxy_address: str  # where the web server answers, for the certificate check
    server_address: str | None  # the address people use, when the machine does not know it (cloud)
    allowed_hosts: tuple[str, ...]
    in_docker: bool
    brands_dir: Path  # the brands that come with this version

    @property
    def master_key_file(self) -> Path:
        return self.state_dir / "master.key"


def _url(value: str) -> str:
    return value.replace("postgresql://", "postgresql+psycopg://", 1)


_BRANDS = Path("/opt/easyradius/current/brands")
if (Path(__file__).parents[3] / "brands").is_dir():
    _BRANDS = Path(__file__).parents[3] / "brands"  # in the source folder


@cache
def config() -> Config:
    env = os.environ.get
    return Config(
        database_url=_url(env("ER_DATABASE_URL", "")),
        owner_database_url=_url(env("ER_OWNER_DATABASE_URL", "")),
        backup_database_url=env("ER_BACKUP_DATABASE_URL", ""),
        radius_database_url=env("ER_RADIUS_DATABASE_URL", ""),
        state_dir=Path(env("ER_STATE_DIR", "/etc/easyradius")),
        agent_socket=Path(env("ER_AGENT_SOCKET", "/run/easyradius-agent/agent.sock")),
        radius_host=env("ER_RADIUS_HOST", "127.0.0.1"),
        self_network=env("ER_SELF_NETWORK", "127.0.0.1/32"),
        proxy_address=env("ER_PROXY_ADDRESS", "127.0.0.1:443"),
        server_address=env("ER_SERVER_ADDRESS") or None,
        allowed_hosts=tuple(h for h in env("ER_ALLOWED_HOSTS", "").split(",") if h),
        in_docker=env("ER_IN_DOCKER", "") == "1",
        brands_dir=Path(env("ER_BRANDS") or _BRANDS),
    )
