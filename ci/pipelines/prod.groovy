// The operator actions on main (ci/pipelines/operator.groovy) for prod (ATI's oan-cluster, helm/environments/prod):
// prod-dry-run and prod-deploy for the pinned chart, prod-rollback to the previous revision. A push to main delivers
// prod through ci/pipelines/main.groovy instead. ATI allows only the Jenkins controller's
// address, so the stage runs on the built-in node's label 'ati-prod-deploy' (one executor, "only jobs with this label"),
// not on the oan-ci-deploy agents, whose addresses change with every launch.
def call() {
    node('ati-prod-deploy') {
        timestamps {
            timeout(time: 45, unit: 'MINUTES') {
                stage(env.PROD_ACTION == 'rollback' ? 'Roll back prod' : env.PROD_DRY_RUN == '1' ? 'Prod dry run' : 'Deploy prod') {
                    checkout scm
                    withEnv(['KUBECONFIG_CREDENTIAL=prod-farmer-kubeconfig', "DRY_RUN=${env.PROD_DRY_RUN ?: '0'}"]) {
                        withCredentials([file(credentialsId: 'prod-farmer-kubeconfig', variable: 'KUBECONFIG')]) {
                            sh(env.PROD_ACTION == 'rollback' ? 'bash ci/deploy/rollback-prod.sh' : 'bash ci/deploy/deploy-prod.sh')
                        }
                    }
                }
            }
        }
    }
}
return this
