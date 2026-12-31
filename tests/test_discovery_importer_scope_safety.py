"""Public program discovery must never be treated as scope authorization."""

from __future__ import annotations

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from core.discovery.importer import import_program
from database.db import Base
from database.models_assets import Asset
from database.models_economic import Program


def _factory():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(bind=engine)
    return sessionmaker(bind=engine, autoflush=False, autocommit=False), engine


def test_public_discovery_import_creates_non_authorized_assets() -> None:
    factory, engine = _factory()
    session = factory()
    try:
        result = import_program(
            {
                "name": "Public Catalog Program",
                "platform": "hackerone",
                "program_url": "https://hackerone.com/public-catalog",
                "domains": ["api.example.test"],
                "wildcards": ["*.example.test"],
                "scope_url": "https://hackerone.com/public-catalog",
                "source": "bounty_targets_data",
            },
            session=session,
        )

        assert "error" not in result
        program = session.query(Program).filter_by(id=result["program_id"]).one()
        assets = session.query(Asset).filter_by(program_id=program.id).all()

        assert program.scope_state == "discovery_only"
        assert program.scope_source == "hackerone"
        assert len(assets) == 2
        assert all(asset.is_in_scope is False for asset in assets)
        assert all(asset.is_active is False for asset in assets)
        assert all(asset.provider_in_scope is None for asset in assets)
        assert all(asset.authorization_state == "discovery_only" for asset in assets)
    finally:
        session.close()
        engine.dispose()


def test_public_refresh_does_not_downgrade_authenticated_import_state() -> None:
    factory, engine = _factory()
    session = factory()
    try:
        result = import_program(
            {
                "name": "Existing Program",
                "platform": "bugcrowd",
                "domains": ["one.example"],
                "source": "public_catalog",
            },
            session=session,
        )
        program = session.query(Program).filter_by(id=result["program_id"]).one()
        legacy_asset = session.query(Asset).filter_by(program_id=program.id).one()
        legacy_asset.is_in_scope = True
        legacy_asset.is_active = True
        legacy_asset.authorization_state = "unknown"
        program.scope_state = "imported_unverified"
        program.scope_source = "bugcrowd_authenticated_api"
        session.commit()
        session.commit()

        refreshed = import_program(
            {
                "name": "Existing Program",
                "platform": "bugcrowd",
                "domains": ["two.example"],
                "source": "public_catalog",
            },
            session=session,
        )
        session.refresh(program)

        assert refreshed["program_id"] == program.id
        assert program.scope_state == "imported_unverified"
        assert program.scope_source == "bugcrowd_authenticated_api"
        assert all(
            asset.authorization_state == "discovery_only" and not asset.is_in_scope
            for asset in session.query(Asset).filter_by(program_id=program.id).all()
        )
    finally:
        session.close()
        engine.dispose()
