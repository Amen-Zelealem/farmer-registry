// Prod (ATI's oan-cluster, helm/environments/prod) is deployed only by the operator actions prod-dry-run and
// prod-deploy on main (ci/pipelines/operator.groovy), never by a merge. ATI allows only the Jenkins controller's
// address, so the stage runs on the built-in node's label 'ati-prod-deploy' (one executor, "only jobs with this label"),
// not on the oan-ci-deploy agents, whose addresses change with every launch.
def call() {
    node('ati-prod-deploy') {
        timestamps {
            timeout(time: 45, unit: 'MINUTES') {
                stage(env.PROD_DRY_RUN == '1' ? 'Prod dry run' : 'Deploy prod') {
                    checkout scm
                    withEnv(['KUBECONFIG_CREDENTIAL=prod-farmer-kubeconfig', "DRY_RUN=${env.PROD_DRY_RUN ?: '0'}"]) {
                        withCredentials([file(credentialsId: 'prod-farmer-kubeconfig', variable: 'KUBECONFIG')]) {
                            sh 'bash ci/deploy/deploy-prod.sh'
                        }
                    }
                }
            }
        }
    }
}
return this
