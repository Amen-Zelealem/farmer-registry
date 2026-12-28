// Operator pipeline: the actions that destroy data, change a release outside the merge path, or need a person to choose.
// On main it deploys prod (ci/pipelines/prod.groovy): prod-dry-run, then prod-deploy, or prod-rollback.
// Job setup (done once by ASMIT, who is the only person who runs this job): a multibranch job whose Script Path is
// "Jenkinsfile.operator", with automatic branch and webhook triggering suppressed. Every build asks for approval by
// 'admin' before anything runs. Merges to develop and staging run their default delivery paths independently.
def call() {
    properties([parameters([
        choice(name: 'OPERATOR_ACTION', choices: ['fresh-install', 'deploy-with-commons-identity', 'deploy-without-services', 'validate-only', 'deploy-with-services', 'prod-dry-run', 'prod-deploy', 'prod-rollback'],
            description: 'develop: fresh-install (backs up the dev registry databases, uninstalls the release, DROPS the databases and installs the pinned chart on an empty database), deploy-with-commons-identity (the normal deploy plus the reviewed Commons staff identity values; needs the farmer-dev-identity-evidence credential), deploy-without-services (the normal deploy without the optional services). staging: fresh-install (backs up, removes the OAN release, DROPS its databases, installs the pinned chart), validate-only (checks the source, changes nothing), deploy-with-services (upgrades the existing OAN release and coordinates the staging services). main: prod-dry-run (server dry run of the pinned chart on ATI prod, changes nothing), prod-deploy (upgrades the prod release to the chart in ci/deploy/oan-chart-prod.json), prod-rollback (rolls the prod release back to the revision deployed before the current one; the database is not restored).')
    ])])
    if (env.CHANGE_ID || !(env.BRANCH_NAME in ['develop', 'staging', 'main'])) {
        error('The operator pipeline runs only on develop, staging or main, never for a pull request')
    }
    if (!params.OPERATOR_ACTION) {
        currentBuild.result = 'NOT_BUILT'
        echo 'Parameters are registered now. Start the build again with Build with Parameters.'
        return
    }
    if (!currentBuild.getBuildCauses('hudson.model.Cause$UserIdCause')) {
        currentBuild.result = 'NOT_BUILT'
        echo 'Operator actions run only when a person starts them, never from branch indexing or a webhook.'
        return
    }
    def allowed = env.BRANCH_NAME == 'main' ? ['prod-dry-run', 'prod-deploy', 'prod-rollback'] :
        env.BRANCH_NAME == 'staging' ? ['fresh-install', 'validate-only', 'deploy-with-services'] : ['fresh-install', 'deploy-with-commons-identity', 'deploy-without-services']
    if (!(params.OPERATOR_ACTION in allowed)) {
        error("${params.OPERATOR_ACTION} is not an action for ${env.BRANCH_NAME}; choose one of ${allowed}")
    }

    // Only ASMIT runs this job: the approval is restricted to the Jenkins 'admin' user.
    input message: "Run '${params.OPERATOR_ACTION}' on ${env.BRANCH_NAME}? fresh-install DROPS the registry databases.", ok: 'Run', submitter: 'admin'
    switch (params.OPERATOR_ACTION) {
        case 'fresh-install': env.DELIVERY_ACTION = 'fresh-install'; break
        case 'validate-only': env.DELIVERY_ACTION = 'validate-only'; break
        case 'deploy-with-commons-identity': env.DELIVERY_ACTION = 'deploy'; env.APPLY_COMMONS_IDENTITY = 'true'; break
        case 'deploy-without-services': env.DELIVERY_ACTION = 'deploy'; env.COORDINATE_SERVICES = 'false'; break
        case 'deploy-with-services': env.DELIVERY_ACTION = 'deploy'; env.COORDINATE_SERVICES = 'true'; break
        case 'prod-dry-run': env.PROD_DRY_RUN = '1'; break
        case 'prod-deploy': env.PROD_DRY_RUN = '0'; break
        case 'prod-rollback': env.PROD_ACTION = 'rollback'; break
    }
    def delivery
    node {
        checkout scm
        def environment = env.BRANCH_NAME == 'main' ? 'prod' : env.BRANCH_NAME == 'staging' ? 'staging' : 'dev'
        delivery = load("ci/pipelines/${environment}.groovy")
    }
    currentBuild.description = "Operator action: ${params.OPERATOR_ACTION}"
    if (env.BRANCH_NAME == 'develop') {
        delivery.call(true)
    } else {
        delivery.call()
    }
}
return this
