# The registry platform's db-seed image with the Farmer extension's seed, as
# OpenG2P's registry repositories build theirs. The platform image brings the
# entrypoint and the generic machinery (load_geo_data.py, sync_geo_widgets.py,
# upload_templates.py); this image adds the extension's metadata, approval
# policy, templates and reporting views, and the Farmer sample loader (run only
# with LOAD_SAMPLE_DATA=true: on every New Dev deploy (ci/deploy/deployment.py) and on staging only
# when the staging build's LOAD_SAMPLE_DATA option is on).
# Build from the repository root:  docker build -f docker/db-seed/Dockerfile .
ARG BASE_IMAGE_VERSION=1.2.2-rc.625
FROM openg2p/openg2p-registry-db-seed:${BASE_IMAGE_VERSION}

# The platform image ships the reference registry's seed; only Farmer's is applied.
RUN rm -rf /seed/meta_data/* /seed/awe_meta_data/* /seed/templates/* /seed/seed-data/*

# The platform runs SQL in path order. site-configuration/ runs after the
# base registry metadata. The AWE directory holds the approval policy and
# the callback secret template, which the platform handles separately.
COPY farmer-extension/src/openg2p_registry_farmer_extension/meta_data/     /seed/meta_data/
COPY farmer-extension/src/openg2p_registry_farmer_extension/awe_meta_data/ /seed/awe_meta_data/

# Templates are uploaded with LOAD_TEMPLATES=true under their file names.
COPY farmer-extension/src/openg2p_registry_farmer_extension/templates/ /seed/templates/

COPY docker/db-seed/sync_geo_levels.py /seed/oan-reporting/sync_geo_levels.py
COPY docker/db-seed/reporting_views.sql /seed/reporting_views.sql

# Sample data (LOAD_SAMPLE_DATA=true). The platform image checks out openg2p-data
# at /openg2p-data; this one checks out the OAN copy at a pinned commit in its place:
# the ETH-OAN pack's farm facts (samples/farms.json), the sample profile photos
# (samples/photos/<individual_id>.webp) and the OAN theme. The sample
# people come from Master Data's API. 22bdfd8 is the merge commit of openg2p-data
# PR #97 on develop (the Gen1 geography; the Gen1 codes of #94), the pack Master
# Data is seeded from, so the sample people's places are known. Same pin as
# Livestock and Crop Sown.
ARG OPENG2P_DATA_REPO=https://github.com/Centre-for-Open-Societal-Systems/openg2p-data.git
ARG OPENG2P_DATA_REF=22bdfd892067433f76c84a5ec590676bc333998a
RUN rm -rf /openg2p-data && mkdir -p /openg2p-data && cd /openg2p-data \
    && git init -q && git remote add origin ${OPENG2P_DATA_REPO} \
    && git fetch -q --depth 1 origin ${OPENG2P_DATA_REF} && git checkout -q FETCH_HEAD \
    && rm -rf .git

# mds_client.py is the registry platform's Master Data client
# (OpenG2P/registry-platform docker/db-seed/mds_client.py at e7e6e269), unchanged.
# Platform images after rc.557 ship it as /seed/mds_client.py; drop this copy
# when the platform pin moves past it.
COPY --chmod=755 docker/db-seed/mds_client.py /seed/
COPY --chmod=755 docker/db-seed/load_sample_data.py /seed/

# OAN theme: the staff-portal theme (palette, background image, logo) is data in
# openg2p-data (themes/oan_theme), checked out above at the one pinned commit.
# Render this registry's entry into the seed tree; it sorts after the registry
# configuration (site-configuration/) and points it at the oan_theme row.
RUN mkdir -p /seed/meta_data/site-configuration  && cd /openg2p-data  && python3 scripts/themes/build_theme_sql.py farmer > /seed/meta_data/site-configuration/90_oan_theme.sql
