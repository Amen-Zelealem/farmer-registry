"""Native Farmer/OAN DDL and repeatable metadata in owned disposable PostgreSQL.

Does not connect to any existing database, import exports or run seed hooks.
"""
from __future__ import annotations

import argparse
import importlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import uuid

ROOT = Path(__file__).resolve().parents[2]
# The OAN-owned sections (meta_data/10, 12, 15 and 18_*.sql); 90_checks.sql
# holds the same list.
OAN_SECTIONS = frozenset((
    'farmer_identity', 'farmer_identity_verification', 'farmer_personal_details',
    'farmer_socio_economic_health', 'farmer_location', 'farmer_photo', 'farmer_phones', 'farmer_documents',
    'farmer_household_lookup', 'household_information', 'farmer_membership', 'farmer_lands',
    'farmer_land_summary', 'farmer_crops', 'farmer_crops_intake', 'farmer_livestock', 'farmer_livestock_intake',
    'farmer_farm_inputs', 'farmer_farm_inputs_intake', 'farmer_enumerator', 'farmer_email'))


def probe(host, mode):
    from sqlalchemy import create_engine, text
    sys.modules['openg2p_registry_extensions'] = importlib.import_module('openg2p_registry_farmer_extension')
    importlib.import_module('openg2p_registry_staff_api.config').Settings.get_config()
    importlib.import_module('openg2p_registry_extensions.app').Initializer()
    from openg2p_fastapi_common.models import BaseORMModel
    engine = create_engine(f'postgresql+psycopg2://postgres@{host}/metadata_check')
    with engine.begin() as connection:
        connection.execute(text('CREATE EXTENSION IF NOT EXISTS pg_trgm'))
    BaseORMModel.metadata.create_all(engine)
    if mode == 'ddl':
        # Synthetic prior values exercise additive backfill across register,
        # history and intake, including intentionally empty/current JSON lists.
        from datetime import date, datetime
        from sqlalchemy import Boolean, Date, DateTime, Integer, JSON, Numeric, Uuid
        models = importlib.import_module('openg2p_registry_extensions.register_domain.models')
        with engine.begin() as connection:
            for mnemonic in ('Farmer','FarmInputs'):
                for index, prefix in enumerate(('G2PRegister','G2PRegisterHistory','G2PIntakeForm')):
                    table = getattr(models,prefix+mnemonic).__table__
                    values = {}
                    for column in table.columns:
                        if column.nullable or column.default is not None or column.server_default is not None:
                            continue
                        kind = column.type
                        if isinstance(kind,DateTime): value = datetime(2026,10,25)
                        elif isinstance(kind,Date): value = date(2026,10,25)
                        elif isinstance(kind,Boolean): value = False
                        elif isinstance(kind,(Integer,Numeric)): value = 1
                        elif isinstance(kind,JSON): value = {}
                        elif isinstance(kind,Uuid): value = str(uuid.uuid4())
                        else: value = ('fixture_'+column.name)[:getattr(kind,'length',None)]
                        values[column.name] = value
                    if mnemonic == 'Farmer':
                        values['source_of_income'] = 'crop'
                    else:
                        values['machinery_type'] = 'tractor'
                        if index == 1:
                            values['machinery_types'] = ['combine_harvester','tractor']
                        elif index == 2:
                            values['machinery_types'] = []
                    values['record_status'] = 'ACTIVE'
                    if mnemonic == 'Farmer' and index == 0:
                        values['internal_record_id'] = '00000000-0000-4000-8000-000000000001'
                    if mnemonic == 'FarmInputs' and index == 0:
                        values['link_internal_record_id'] = '00000000-0000-4000-8000-000000000002'
                        values['water_sources'] = ['rainfall','irrigation_surface']
                    connection.execute(table.insert().values(**values))
                    if mnemonic == 'Farmer' and index == 0:
                        farmer = dict(values)
            for suffix, key, parent, extra in (
                ('Land','00000000-0000-4000-8000-000000000002',farmer['internal_record_id'],
                 {'land_size':1.5,'unit':'HECTARE','land_ownership_type':'owner'}),
                ('Crop','00000000-0000-4000-8000-000000000003','00000000-0000-4000-8000-000000000002',
                 {'commodity':'maize'}),
                # Second parcel, and rows saved the old way (linked to a land) next to rows linked to the
                # farmer. The metadata passes below run 25_child_rows_to_farmer.sql over them.
                ('Land','00000000-0000-4000-8000-000000000004',farmer['internal_record_id'],
                 {'land_size':2.0,'unit':'HECTARE','land_ownership_type':'owner'}),
                ('Crop','00000000-0000-4000-8000-000000000005','00000000-0000-4000-8000-000000000004',
                 {'commodity':'sorghum'}),
                ('Livestock','00000000-0000-4000-8000-000000000006','00000000-0000-4000-8000-000000000002',
                 {'livestock_type':'cattle','head_count':2}),
                ('Crop','00000000-0000-4000-8000-000000000007',farmer['internal_record_id'],
                 {'commodity':'CROP_BREAD_WHEAT'}),
                ('Crop','00000000-0000-4000-8000-000000000008',farmer['internal_record_id'],
                 {'commodity':'maize'}),
                ('Livestock','00000000-0000-4000-8000-000000000009',farmer['internal_record_id'],
                 {'livestock_type':'goat','head_count':3})):
                table = getattr(models,'G2PRegister'+suffix).__table__
                values = {k:v for k,v in farmer.items() if k in table.c}
                values.update(internal_record_id=key,link_internal_record_id=parent,**extra)
                if 'functional_record_id' in table.c:
                    values['functional_record_id'] = 'FIX-' + key[-4:]
                connection.execute(table.insert().values(**values))
        print(json.dumps({'native_ddl':'PASS','tables':len(BaseORMModel.metadata.tables)}))
    else:
        with engine.connect() as connection:
            assert connection.execute(text("SELECT section_id FROM g2p_register_sections WHERE section_mnemonic='intake_fr_farmer_crops'")).scalar_one() == 'farmer_crop_crop_details_intake_section_01'
            sections = connection.execute(text('SELECT section_id, section_ui_schema FROM g2p_register_sections ORDER BY section_id')).all()
            # Full section trees, bindings and labels must replay identically.
            result = {'sections': [list(row) for row in sections]}
            for name in ('g2p_intake_form_ui_tab_sections','g2p_register_ui_tab_sections','registry_languages'):
                rows = connection.execute(text(f'SELECT * FROM {name}')).mappings().all()
                result[name] = sorted([dict(row) for row in rows],key=lambda row:json.dumps(row,sort_keys=True,default=str))
            for prefix in ('g2p_register_','g2p_register_history_','g2p_intake_form_'):
                assert connection.execute(text(f'SELECT income_sources FROM {prefix}farmers')).scalar_one() == ['crop']
            expected = (['tractor'],['combine_harvester','tractor'],[])
            for prefix, values in zip(('g2p_register_','g2p_register_history_','g2p_intake_form_'),expected):
                assert connection.execute(text(f'SELECT machinery_types FROM {prefix}farm_inputs')).scalar_one() == values
                assert connection.execute(text(f'SELECT machinery_type FROM {prefix}farm_inputs')).scalar_one() == 'tractor'
            def widgets(node):
                if isinstance(node, dict):
                    if 'widget' in node:
                        yield node
                    for value in node.values():
                        yield from widgets(value)
                elif isinstance(node, list):
                    for value in node:
                        yield from widgets(value)
            bound = set(connection.execute(text('SELECT section_id FROM g2p_intake_form_ui_tab_sections UNION SELECT section_id FROM g2p_register_ui_tab_sections')).scalars())
            fin_sections = 0
            for section_id, schema in sections:
                if section_id not in bound:
                    continue
                actual = list(widgets(schema))
                # The inputs only: Identity shows PSUT; the source systems' IDs are in Import Information, which is closed.
                fin = [w for w in actual if isinstance(w.get('widget-data-path'), str) and w['widget-data-path'].endswith('.foundational_id')
                       and w.get('widget-readonly') is not True]
                if not fin:
                    continue
                fin_sections += 1
                assert len(fin) == 1, (section_id, 'duplicate FIN inputs', fin)
                # Staff type the Fayda ID; approval is the control. Verification
                # is the platform's id-authentication widget on the record.
                assert fin[0].get('widget') == 'oan-fayda-id' and fin[0].get('widget-readonly') is False
                assert fin[0].get('widget-required') is False
                assert not any(w.get('widget') == 'oan-identity-verification' for w in actual), section_id
            assert fin_sections, 'No bound Farmer FIN input was checked'
            assert any(w.get('widget') == 'id-authentication' for _, schema in sections
                       if _ == 'farmer_identity_verification' for w in widgets(schema)), 'id-authentication section missing'
            section_map = dict(sections)
            for section_id, fields in {
                'farmer_household_lookup': {'is_household_head'},
                'household_information': {'number_of_male_members', 'number_of_female_members'},
            }.items():
                assert section_id in bound, (section_id, 'household section is not bound')
                found = {w.get('widget-id') or w.get('column-key') for w in widgets(section_map[section_id])}
                assert fields <= found, (section_id, fields-found)
            # Every dropdown reads Master Data; a static list is only ever a yes/no,
            # except the land summary's derived ownership display.
            for section_id, schema in sections:
                if section_id not in OAN_SECTIONS:
                    continue
                for w in widgets(schema):
                    source = w.get('widget-data-source') or {}
                    if (w.get('widget') in ('select', 'multi-select') and source.get('type') == 'static'
                            and not (section_id == 'farmer_land_summary' and w.get('widget-id') == 'land_ownership')):
                        values = {type(o.get('value')) for o in source.get('options', [])}
                        assert values <= {bool}, (section_id, w.get('widget-id') or w.get('column-key'), 'choice list inside the registry')
                    if w.get('widget') in ('select', 'multi-select') and source.get('type') == 'api':
                        assert source.get('service') in ('attributes', 'master-data', 'register'), (section_id, source)
            for section_id, schema in sections:
                if section_id == 'farmer_socio_economic_health':
                    raw = json.dumps(schema)
                    assert 'income_sources' in raw and 'multi-select' in raw
                    assert 'contains' in raw
            print(json.dumps(result,sort_keys=True,default=str))
    engine.dispose()


def run():
    suffix = uuid.uuid4().hex[:10]
    network = f'oan-farmer-metadata-{suffix}'
    database = network + '-db'
    owner = 'oan.farmer.metadata.owner=' + suffix
    created_network = created_database = False
    image = os.environ.get('OAN_METADATA_TEST_IMAGE','oan/farmer-deploy-tests:20261025')

    def command(*args, data=None):
        result = subprocess.run(args,input=data,capture_output=True)
        if result.returncode:
            raise RuntimeError(result.stderr.decode(errors='replace')[-3000:])
        return result.stdout

    def native(mode):
        return command('docker','run','--rm','--memory=768m','--network',network,'--entrypoint','python',
            '-v',f'{ROOT.as_posix()}:/repo:ro','-e','PYTHONPATH=/repo/farmer-extension/src',
            '-e','REGISTRY_EXTENSION_MODULE=openg2p_registry_farmer_extension',image,
            '/repo/ci/validation/check_native_metadata.py','--probe',database,mode)

    try:
        command('docker','network','create','--label',owner,network)
        created_network = True
        command('docker','run','--detach','--memory=256m','--name',database,'--network',network,'--label',owner,
            '-e','POSTGRES_HOST_AUTH_METHOD=trust','-e','POSTGRES_DB=metadata_check','postgres:15-alpine')
        created_database = True
        for _ in range(120):
            # A real query over TCP, not only pg_isready: the first-boot server restarts before it accepts connections.
            ready = subprocess.run(['docker','exec',database,'psql','-X','-h','127.0.0.1','-U','postgres','-Atc','SELECT 1'],capture_output=True)
            if ready.returncode == 0:
                break
            time.sleep(0.25)
        else:
            raise RuntimeError('Disposable PostgreSQL startup timed out')
        print(native('ddl').decode().splitlines()[-1],flush=True)
        package = ROOT/'farmer-extension/src/openg2p_registry_farmer_extension'
        # As on a deployment: the staff API's data migrations, then the seed. Then OAN's checks.
        files = (sorted((package/'data_migrations').glob('*.sql')) + sorted((package/'meta_data').rglob('*.sql'))
                 + sorted((ROOT/'ci/validation/seed_checks').glob('*.sql')))
        snapshots = []
        for attempt in (1, 2, 3):
            # The first replay models a new database. The next two replay over
            # historical section rows left by an upgrade: the three _record
            # sections were emitted by the section seed before 5800779, and
            # the personal-details copy held required radio widgets for these
            # two questions. They have no tab attachment on the upgraded DB.
            if attempt == 2:
                legacy_sections = b"""
                CREATE OR REPLACE FUNCTION pg_temp.legacy_radio_widgets(node jsonb) RETURNS jsonb
                LANGUAGE plpgsql IMMUTABLE AS $$
                DECLARE result jsonb;
                BEGIN
                  IF jsonb_typeof(node) = 'object' THEN
                    SELECT COALESCE(jsonb_object_agg(entry.key, pg_temp.legacy_radio_widgets(entry.value)), '{}')
                      INTO result FROM jsonb_each(node) entry;
                    IF result->>'widget-id' IN ('knows_exact_birth_date', 'has_personal_phone') THEN
                      result := jsonb_set(result, '{widget}', '"radio"'::jsonb, true);
                      result := jsonb_set(result, '{widget-required}', 'true'::jsonb, true);
                      result := jsonb_set(result, '{widget-data-format}', '{"layout":"horizontal"}'::jsonb, true);
                      IF result->>'widget-id' = 'has_personal_phone' THEN
                        result := jsonb_set(result, '{widget-label}', '"personal_phone_question"'::jsonb, true);
                      END IF;
                    END IF;
                    RETURN result;
                  ELSIF jsonb_typeof(node) = 'array' THEN
                    SELECT COALESCE(jsonb_agg(pg_temp.legacy_radio_widgets(entry.value) ORDER BY entry.ordinality), '[]')
                      INTO result FROM jsonb_array_elements(node) WITH ORDINALITY entry(value, ordinality);
                    RETURN result;
                  END IF;
                  RETURN node;
                END $$;

                INSERT INTO public.g2p_register_sections
                (register_id, section_id, section_register_id, is_core_section, section_mnemonic,
                 section_description, documents_required, no_of_verifications_required, is_list,
                 section_weightage, section_ui_schema, cr_auto_approve_for_bene_portal,
                 cr_auto_approve_for_agent_portal, cr_auto_approve_for_staff_portal,
                 cr_auto_approve_for_partner)
                SELECT register_id, 'farmer_personal_details_record', section_register_id, is_core_section,
                       'farmer_personal_details_record', section_description, documents_required,
                       no_of_verifications_required, is_list, section_weightage,
                       jsonb_set(pg_temp.legacy_radio_widgets(section_ui_schema), '{section-id}',
                                 '"farmer_personal_details_record"'::jsonb),
                       cr_auto_approve_for_bene_portal, cr_auto_approve_for_agent_portal,
                       cr_auto_approve_for_staff_portal, cr_auto_approve_for_partner
                FROM public.g2p_register_sections WHERE section_id = 'farmer_personal_details';

                INSERT INTO public.g2p_register_sections
                (register_id, section_id, section_register_id, is_core_section, section_mnemonic,
                 section_description, documents_required, no_of_verifications_required, is_list,
                 section_weightage, section_ui_schema, cr_auto_approve_for_bene_portal,
                 cr_auto_approve_for_agent_portal, cr_auto_approve_for_staff_portal,
                 cr_auto_approve_for_partner)
                SELECT s.register_id, old.old_id, s.section_register_id, s.is_core_section, old.old_id,
                       s.section_description, s.documents_required, s.no_of_verifications_required,
                       s.is_list, s.section_weightage,
                       jsonb_set(s.section_ui_schema, '{section-id}', to_jsonb(old.old_id)),
                       s.cr_auto_approve_for_bene_portal, s.cr_auto_approve_for_agent_portal,
                       s.cr_auto_approve_for_staff_portal, s.cr_auto_approve_for_partner
                FROM public.g2p_register_sections s
                CROSS JOIN (VALUES
                  ('farmer_location_record', 'farmer_location'),
                  ('farmer_socio_economic_health_record', 'farmer_socio_economic_health')
                ) old(old_id, source_id)
                WHERE s.section_id = old.source_id;
                """
                command('docker', 'exec', '-i', database, 'psql', '-X', '-U', 'postgres', '-d', 'metadata_check',
                        '-v', 'ON_ERROR_STOP=1', data=legacy_sections)
            for path in files:
                try:
                    command('docker','exec','-i',database,'psql','-X','-U','postgres','-d','metadata_check',
                        '-v','ON_ERROR_STOP=1',data=path.read_bytes())
                except RuntimeError as error:
                    raise RuntimeError(f'{path.relative_to(ROOT)}: {error}') from error
            snapshots.append(native('snapshot').decode().splitlines()[-1])
        assert snapshots[1] == snapshots[2], 'Repeated metadata over legacy rows differs'
        # Once the old radio section is attached to a live tab the dropdown
        # check must reject it, rather than ignore a now-visible stale form.
        command('docker', 'exec', '-i', database, 'psql', '-X', '-U', 'postgres', '-d', 'metadata_check',
                '-v', 'ON_ERROR_STOP=1', data=b"""
                INSERT INTO public.g2p_register_ui_tab_sections
                (tab_section_id, register_id, tab_id, section_id, section_order)
                VALUES ('farmer_farmer_tab__farmer_personal_details_record',
                        'a1a4d25a-1cd4-4356-abac-985a0b3c6bcd', 'farmer_farmer_tab',
                        'farmer_personal_details_record', 99);
                """)
        visible_legacy = subprocess.run(
            ['docker', 'exec', '-i', database, 'psql', '-X', '-U', 'postgres', '-d', 'metadata_check',
             '-v', 'ON_ERROR_STOP=1'], input=(ROOT/'ci/validation/seed_checks/90_checks.sql').read_bytes(),
            capture_output=True)
        message = visible_legacy.stderr.decode(errors='replace') + visible_legacy.stdout.decode(errors='replace')
        assert visible_legacy.returncode != 0 and 'Farmer Yes/No dropdown copies changed unexpectedly' in message, message[-3000:]
        command('docker', 'exec', '-i', database, 'psql', '-X', '-U', 'postgres', '-d', 'metadata_check',
                '-v', 'ON_ERROR_STOP=1', data=b"""
                DELETE FROM public.g2p_register_ui_tab_sections
                WHERE tab_section_id = 'farmer_farmer_tab__farmer_personal_details_record';
                """)
        reporting = (ROOT/'docker/db-seed/reporting_views.sql').read_bytes()
        def sql(data):
            command('docker','exec','-i',database,'psql','-X','-U','postgres','-d','metadata_check',
                '-v','ON_ERROR_STOP=1',data=data)
        # The passes above ran 25_child_rows_to_farmer.sql twice: nothing may still link to a land, and the
        # direct-to-farmer rows (and the two the migration moved) stay on the one farmer.
        sql(b"""DO $$ BEGIN
          IF (SELECT count(*) FROM g2p_register_crops WHERE link_internal_record_id IN (SELECT internal_record_id FROM g2p_register_lands))
           + (SELECT count(*) FROM g2p_register_livestocks WHERE link_internal_record_id IN (SELECT internal_record_id FROM g2p_register_lands))
           + (SELECT count(*) FROM g2p_register_farm_inputs WHERE link_internal_record_id IN (SELECT internal_record_id FROM g2p_register_lands)) <> 0
          THEN RAISE EXCEPTION 'A child row is still linked to a land after migration'; END IF;
          IF (SELECT count(*) FROM g2p_register_crops WHERE link_internal_record_id='00000000-0000-4000-8000-000000000001') <> 4
          OR (SELECT count(*) FROM g2p_register_livestocks WHERE link_internal_record_id='00000000-0000-4000-8000-000000000001') <> 2
          THEN RAISE EXCEPTION 'Migrated and direct child rows are not all on the farmer'; END IF; END $$;""")
        # Rows added after the migration: a farmer with no land and farmer-level rows, plus rows still linked to
        # the second parcel (an older client, or a replay before the migration ran), so the views read both.
        sql(b"""
        INSERT INTO g2p_register_farmers SELECT (jsonb_populate_record(NULL::g2p_register_farmers, to_jsonb(f) ||
          jsonb_build_object('internal_record_id','00000000-0000-4000-8000-000000000010','functional_record_id','FIX-0010','search_text','FIX-0010'))).*
          FROM g2p_register_farmers f WHERE internal_record_id='00000000-0000-4000-8000-000000000001';
        INSERT INTO g2p_register_livestocks SELECT (jsonb_populate_record(NULL::g2p_register_livestocks, to_jsonb(c) ||
          jsonb_build_object('internal_record_id','00000000-0000-4000-8000-000000000011','functional_record_id','FIX-0011','search_text','FIX-0011',
            'link_internal_record_id','00000000-0000-4000-8000-000000000010','head_count',4))).*
          FROM g2p_register_livestocks c WHERE internal_record_id='00000000-0000-4000-8000-000000000006';
        INSERT INTO g2p_register_farm_inputs SELECT (jsonb_populate_record(NULL::g2p_register_farm_inputs, to_jsonb(c) ||
          jsonb_build_object('internal_record_id','00000000-0000-4000-8000-000000000012','functional_record_id','FIX-0012','search_text','FIX-0012',
            'link_internal_record_id','00000000-0000-4000-8000-000000000010','fertilizer_use',true))).*
          FROM g2p_register_farm_inputs c LIMIT 1;
        INSERT INTO g2p_register_crops SELECT (jsonb_populate_record(NULL::g2p_register_crops, to_jsonb(c) ||
          jsonb_build_object('internal_record_id','00000000-0000-4000-8000-000000000013','functional_record_id','FIX-0013','search_text','FIX-0013',
            'link_internal_record_id','00000000-0000-4000-8000-000000000004','commodity','CROP_MILLET'))).*
          FROM g2p_register_crops c LIMIT 1;
        INSERT INTO g2p_register_livestocks SELECT (jsonb_populate_record(NULL::g2p_register_livestocks, to_jsonb(c) ||
          jsonb_build_object('internal_record_id','00000000-0000-4000-8000-000000000014','functional_record_id','FIX-0014','search_text','FIX-0014',
            'link_internal_record_id','00000000-0000-4000-8000-000000000004','head_count',5))).*
          FROM g2p_register_livestocks c WHERE internal_record_id='00000000-0000-4000-8000-000000000006';
        INSERT INTO g2p_register_farm_inputs SELECT (jsonb_populate_record(NULL::g2p_register_farm_inputs, to_jsonb(c) ||
          jsonb_build_object('internal_record_id','00000000-0000-4000-8000-000000000015','functional_record_id','FIX-0015','search_text','FIX-0015',
            'link_internal_record_id','00000000-0000-4000-8000-000000000004','improved_seed_use',true))).*
          FROM g2p_register_farm_inputs c LIMIT 1;""")
        # farmer 1: two parcels (3.5 ha), crops from direct, migrated and legacy rows with maize counted once (4),
        # livestock 2 (migrated) + 3 (direct) + 5 (legacy parcel) = 10; farmer 2: no land, 4 head, own fertilizer.
        totals_check = b"""DO $$ DECLARE a record; b record; BEGIN
          SELECT * INTO a FROM fr_rpt_farmer WHERE farmer_id='00000000-0000-4000-8000-000000000001';
          SELECT * INTO b FROM fr_rpt_farmer WHERE farmer_id='00000000-0000-4000-8000-000000000010';
          IF (SELECT count(*) FROM fr_rpt_farmer) <> 2 OR (SELECT count(*) FROM fr_rpt_land) <> 2
          THEN RAISE EXCEPTION 'Native reporting aggregate mismatch: row counts'; END IF;
          IF a.parcel_count <> 2 OR a.total_land_ha <> 3.5 OR a.main_crop_count <> 4
             OR a.main_crop_codes <> 'CROP_BREAD_WHEAT, CROP_MILLET, maize, sorghum'
          THEN RAISE EXCEPTION 'Native reporting aggregate mismatch: farmer 1 land and crops %', row_to_json(a); END IF;
          IF a.livestock_head_total <> 10 OR NOT a.keeps_livestock OR a.fertilizer_use OR NOT a.improved_seed_use
             OR NOT a.uses_any_modern_input
          THEN RAISE EXCEPTION 'Native reporting aggregate mismatch: farmer 1 livestock and inputs %', row_to_json(a); END IF;
          IF b.parcel_count <> 0 OR b.has_land OR b.total_land_ha IS NOT NULL OR b.main_crop_count <> 0
             OR b.livestock_head_total <> 4 OR NOT b.fertilizer_use OR b.improved_seed_use
          THEN RAISE EXCEPTION 'Native reporting aggregate mismatch: landless farmer %', row_to_json(b); END IF;
          IF (SELECT sum(livestock_head_total) FROM fr_rpt_farmer) <> 14
          THEN RAISE EXCEPTION 'Native reporting aggregate mismatch: head total lost or double counted'; END IF;
          IF pg_typeof(a.livestock_head_total)::text <> 'numeric'
          THEN RAISE EXCEPTION 'livestock_head_total is no longer numeric'; END IF;
          IF (SELECT count(*) FROM fr_rpt_farmer_main_crop WHERE farmer_id='00000000-0000-4000-8000-000000000001') <> 4
             OR (SELECT count(*) FROM fr_rpt_farmer_main_crop WHERE farmer_id='00000000-0000-4000-8000-000000000010') <> 0
          THEN RAISE EXCEPTION 'Native reporting aggregate mismatch: main crop rows'; END IF;
          -- A parcel only reports rows still linked to it; farmer-level rows are not given to a parcel.
          IF (SELECT sum(livestock_head_total) FROM fr_rpt_land) <> 5
             OR (SELECT livestock_head_total FROM fr_rpt_land WHERE land_id='00000000-0000-4000-8000-000000000002') <> 0
             OR (SELECT improved_seed_use FROM fr_rpt_land WHERE land_id='00000000-0000-4000-8000-000000000002')
             OR NOT (SELECT improved_seed_use FROM fr_rpt_land WHERE land_id='00000000-0000-4000-8000-000000000004')
          THEN RAISE EXCEPTION 'Native reporting aggregate mismatch: parcel attribution invented'; END IF;
        END $$;"""
        for attempt in (1,2):
            command('docker','exec','-i',database,'psql','-X','-U','postgres','-d','metadata_check',
                '-v','ON_ERROR_STOP=1',data=reporting)
            if attempt == 1:
                command('docker','exec','-i',database,'psql','-X','-U','postgres','-d','metadata_check',
                    '-v','ON_ERROR_STOP=1',data=b'GRANT SELECT ON fr_rpt_land TO PUBLIC;')
        sql(totals_check)
        sql(b"DO $$ BEGIN IF NOT has_table_privilege('public','fr_rpt_land','SELECT') THEN RAISE EXCEPTION 'Reader grant lost'; END IF; END $$;")
        # The same rows after a refresh give the same answer.
        sql(b'REFRESH MATERIALIZED VIEW CONCURRENTLY fr_rpt_land; REFRESH MATERIALIZED VIEW CONCURRENTLY fr_rpt_farmer;')
        sql(totals_check)
        # Replay the migration with legacy parcel rows present: they move to the farmer, so the farmer totals
        # do not change (nothing lost, nothing counted twice) and the parcels give up their legacy rows.
        sql((ROOT/'farmer-extension/src/openg2p_registry_farmer_extension/data_migrations/25_child_rows_to_farmer.sql').read_bytes())
        sql(b'REFRESH MATERIALIZED VIEW CONCURRENTLY fr_rpt_land; REFRESH MATERIALIZED VIEW CONCURRENTLY fr_rpt_farmer;')
        sql(b"""DO $$ DECLARE a record; BEGIN
          SELECT * INTO a FROM fr_rpt_farmer WHERE farmer_id='00000000-0000-4000-8000-000000000001';
          IF a.main_crop_count <> 4 OR a.livestock_head_total <> 10 OR NOT a.improved_seed_use OR a.total_land_ha <> 3.5
             OR (SELECT sum(livestock_head_total) FROM fr_rpt_farmer) <> 14
             OR (SELECT sum(livestock_head_total) FROM fr_rpt_land) <> 0
          THEN RAISE EXCEPTION 'Native reporting aggregate mismatch: after migration replay %', row_to_json(a); END IF;
        END $$;""")
        # A multi-select saved as a plain string (staging, 13 Nov) must not stop the views: they read it as a
        # one-item list and the replay and refresh still pass.
        command('docker','exec','-i',database,'psql','-X','-U','postgres','-d','metadata_check',
            '-v','ON_ERROR_STOP=1',data=b"""UPDATE g2p_register_farmers SET income_sources='"other"'::json; UPDATE g2p_register_farm_inputs SET water_sources='"rainfall"'::json;""")
        command('docker','exec','-i',database,'psql','-X','-U','postgres','-d','metadata_check',
            '-v','ON_ERROR_STOP=1',data=reporting)
        command('docker','exec','-i',database,'psql','-X','-U','postgres','-d','metadata_check',
            '-v','ON_ERROR_STOP=1',data=b"DO $$ BEGIN IF EXISTS (SELECT 1 FROM fr_rpt_farmer WHERE income_sources::text <> '[\"other\"]' OR profile_fields_present IS NULL) THEN RAISE EXCEPTION 'A string multi-select was not read as a list'; END IF; END $$; REFRESH MATERIALIZED VIEW CONCURRENTLY fr_rpt_farmer;")
        print(json.dumps({'registry':'farmer','metadata_passes':3,'sql_files_per_pass':len(files),
            'metadata_identical':True,'reporting_replays':2,'reader_grants_preserved':True,'concurrent_refresh':True,'existing_environment_modified':False}),flush=True)
    finally:
        # Names are random, and cleanup additionally verifies our exact owner label.
        if created_database:
            actual = command('docker','inspect','--format','{{index .Config.Labels "oan.farmer.metadata.owner"}}',database).decode().strip()
            if actual != suffix:
                raise RuntimeError('Disposable database owner mismatch; refusing cleanup')
            command('docker','rm','--force',database)
        if created_network:
            actual = command('docker','network','inspect','--format','{{index .Labels "oan.farmer.metadata.owner"}}',network).decode().strip()
            if actual != suffix:
                raise RuntimeError('Disposable network owner mismatch; refusing cleanup')
            command('docker','network','rm',network)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--probe',nargs=2,metavar=('HOST','MODE'))
    args = parser.parse_args()
    if args.probe:
        probe(*args.probe)
    else:
        run()
