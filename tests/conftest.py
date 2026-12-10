#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""QA37 P1-2：单测绝不写生产 state/。

每个测试自动隔离：
- SyncService.SNAP_DIR → pytest 临时目录（mkdtemp 语义，用后即焚）；
- 进程 cwd → 临时目录（sso.py migrate/rollback 的相对 "state/" 落点随之隔离，
  即使测试自身忘记隔离也不会污染仓库/生产 state）。
"""
import os

import pytest


@pytest.fixture(autouse=True)
def _isolate_state_dirs(tmp_path, monkeypatch):
    import service.sync_service as sync_service
    monkeypatch.setattr(sync_service, "SNAP_DIR", str(tmp_path / "snapshots"))
    monkeypatch.chdir(tmp_path)
    yield
