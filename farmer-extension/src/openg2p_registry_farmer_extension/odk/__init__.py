"""ODK submissions as Farmer intakes: enricher.py and transform.py map them onto the form.

The connector polls ODK Central and posts each submission to the Partner API as
a signed envelope (data model mnemonic ODK_TO_FARMER_INTAKE, row id
odk_to_farmer_intake, meta_data/data-models/data_models.sql). members.py makes
each additional farmer of a submission a farmer record of their own.

The Partner API checks and intake creator are shared in ingestion_pipeline/.
"""
