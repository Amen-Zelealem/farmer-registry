// A push to main delivers prod (ATI's oan-cluster, helm/environments/prod): it builds the images from main's tree as
// <version>-rc.<BUILD_NUMBER> (a release candidate: oan-helm docs/chart-channels.md), pushes them to ECR, packages the
// chart with them, deploys that chart to prod after a server dry run, and publishes the same archive to oan-helm
// repository/main/. main is updated only by merging
// staging, so the tree is one develop and staging already ran; the approved pull request is the approval.
// The operator actions prod-dry-run and prod-deploy (ci/pipelines/operator.groovy) stay for the pinned chart.
def call() {
    pipeline {
        agent any
        options {
            skipDefaultCheckout(true)
            disableConcurrentBuilds()
            // Build agents are on-demand spot machines: if one is reclaimed mid-build, run the build again.
            retry(count: 2, conditions: [agent(), nonresumable()])
            timestamps()
            timeout(time: 120, unit: 'MINUTES')
        }
        environment {
            DELIVERY_ENVIRONMENT = 'prod'
            AWS_REGION = 'ap-south-1'
            HELM_RELEASE = 'farmer-registry'
            HELM_NAMESPACE = 'farmer'
            KUBECONFIG_CREDENTIAL = 'prod-farmer-kubeconfig'
            // A maintainer's token for now; the GitHub App replaces this credential when it is configured.
            OAN_HELM_FORK_CRED_ID = 'oan-helm-fork-token'
        }
        stages {
            stage('Test') {
                steps {
                    checkout scm
                    dir('service-outcomes') { deleteDir() }
                    script {
                        if (env.BRANCH_NAME != 'main' || env.CHANGE_ID) { error('Prod delivery requires the main branch') }
                        env.SOURCE_COMMIT = sh(returnStdout: true, script: 'git rev-parse --verify HEAD').trim()
                        if (!(env.SOURCE_COMMIT ==~ /[0-9a-f]{40}/)) { error('Invalid source commit') }
                        env.IMAGE_TAG = sh(returnStdout: true,
                            script: 'python3 ci/deploy/image_names.py tag rc "$BUILD_NUMBER"').trim()
                        // ci/delivery.py publication records the action; a main build always deploys.
                        env.DELIVERY_ACTION = 'deploy'
                        currentBuild.description = 'Prod ' + env.IMAGE_TAG
                    }
                    sh '''
                        set -eu
                        docker build -t "oan-ci/validation:$IMAGE_TAG" ci/validation
                        docker run --rm --user "$(id -u):$(id -g)" \
                          -v "$PWD:/repo:ro" "oan-ci/validation:$IMAGE_TAG" \
                          bash ci/validation/validate.sh
                    '''
                }
            }
            stage('Checks green') {
                // Nothing reaches prod unless every GitHub check of this commit passed (ci/deploy/require-green-checks.sh).
                steps {
                    withCredentials([usernamePassword(credentialsId: "${OAN_HELM_FORK_CRED_ID}", usernameVariable: 'GH_USER', passwordVariable: 'GH_TOKEN')]) {
                        sh 'bash ci/deploy/require-green-checks.sh Centre-for-Open-Societal-Systems/farmer-registry "$SOURCE_COMMIT"'
                    }
                }
            }
            stage('Build') {
                steps {
                    sh 'bash ci/build/images.sh "$IMAGE_TAG"'
                }
            }
            stage('Publish images') {
                steps {
                    withCredentials([[$class: 'AmazonWebServicesCredentialsBinding', credentialsId: 'aws-ecr-creds']]) {
                        script {
                            env.ECR_REGISTRY = sh(returnStdout: true, script: '''
                              set +x
                              account=$(aws sts get-caller-identity --query Account --output text)
                              case "$account" in *[!0-9]*|'') exit 1 ;; esac
                              test "${#account}" = 12
                              printf '%s.dkr.ecr.%s.amazonaws.com' "$account" "$AWS_REGION"
                            ''').trim()
                        }
                        sh 'bash ci/build/publish-images.sh'
                        // Only the digests, for the stage "Package chart".
                        stash name: 'image-digests', includes: 'service-outcomes/registry-images.tsv'
                    }
                }
            }
            stage('Package chart') {
                // helm/openg2p-farmer-registry with this build's images, packaged for prod (ci/deploy/package_chart.py).
                // The deploy installs this archive and "Publish chart" publishes the same one.
                agent { label 'oan-ci-deploy' }
                options { timeout(time: 15, unit: 'MINUTES') }
                steps {
                    checkout scm
                    sh 'mkdir -p service-outcomes && rm -f service-outcomes/registry-images.tsv'
                    unstash 'image-digests'
                    script {
                        def subject = sh(returnStdout: true, script: 'git log -1 --pretty=%s').trim()
                        withEnv(["COMMIT_SUBJECT=${subject}"]) {
                            sh 'python3 ci/deploy/package_chart.py package'
                        }
                    }
                    stash name: 'built-chart', includes: 'built-chart/**'
                }
            }
            stage('Deploy prod') {
                // ATI allows only the Jenkins controller's address, so this stage runs on the built-in node's label
                // (one executor, "only jobs with this label"), shared with the operator job. The dry run goes first in
                // the same shell: if it, the cluster check, the hosts check or the downgrade check fails, nothing is
                // applied. --atomic in deploy-prod.sh restores the previous revision when the upgrade fails; database
                // changes made by the startup migrations stay.
                agent { label 'ati-prod-deploy' }
                options { timeout(time: 45, unit: 'MINUTES') }
                steps {
                    checkout scm
                    sh 'rm -rf built-chart'
                    unstash 'built-chart'
                    withCredentials([file(credentialsId: 'prod-farmer-kubeconfig', variable: 'KUBECONFIG')]) {
                        sh '''
                            set -eu
                            BUILT_CHART_DIR="$PWD/built-chart" DRY_RUN=1 bash ci/deploy/deploy-prod.sh
                            BUILT_CHART_DIR="$PWD/built-chart" DRY_RUN=0 bash ci/deploy/deploy-prod.sh
                        '''
                    }
                    script { currentBuild.description = 'Prod runs ' + env.IMAGE_TAG }
                }
            }
            stage('Connector prod') {
                // The ODK connector beside the registry just deployed: oan-helm's ATI connector release (images pinned there,
                // ci/deploy/connector-prod.sh), then the definitions in helm/environments/prod/farmer-connector-definitions.yaml.
                // On the controller for the same reason as the deploy. A failure leaves the registry running and the build
                // UNSTABLE, so the chart is still published.
                agent { label 'ati-prod-deploy' }
                options { timeout(time: 30, unit: 'MINUTES') }
                steps {
                    checkout scm
                    catchError(buildResult: 'UNSTABLE', stageResult: 'FAILURE') {
                        withCredentials([file(credentialsId: 'prod-farmer-kubeconfig', variable: 'KUBECONFIG')]) {
                            sh '''
                                set -eu
                                bash ci/deploy/connector-prod.sh
                                bash ci/deploy/connector-definitions.sh prod
                            '''
                        }
                    }
                }
            }
            stage('Publish chart') {
                // After the deploy (a failed deploy fails the build, so this never runs for it): add the archive to
                // oan-helm repository/main/. If publishing fails the stage is UNSTABLE; prod already runs the build.
                agent { label 'oan-ci-deploy' }
                options { timeout(time: 15, unit: 'MINUTES') }
                steps {
                    checkout scm
                    sh 'rm -rf built-chart'
                    unstash 'built-chart'
                    catchError(buildResult: 'UNSTABLE', stageResult: 'UNSTABLE') {
                        withCredentials([usernamePassword(credentialsId: "${OAN_HELM_FORK_CRED_ID}", usernameVariable: 'GH_USER', passwordVariable: 'GH_TOKEN')]) {
                            sh 'python3 ci/deploy/package_chart.py publish'
                        }
                    }
                }
            }
        }
        post {
            failure {
                script {
                    // Mail the DevOps list and the commit author; a controller without SMTP must not hide the failure.
                    try {
                        def author = ''
                        try { author = sh(script: "git log -1 --pretty=format:'%ae'", returnStdout: true).trim() } catch (ignored) { author = '' }
                        def recipients = ['simretyibeltal@gmail.com', 'pavanns.ns@gmail.com']
                        if (author && !author.contains('noreply')) { recipients = [author] + recipients }
                        mail(
                            to: recipients.unique().join(', '),
                            subject: "Build FAILED: ${env.JOB_NAME} #${env.BUILD_NUMBER}",
                            body: "Farmer Registry prod build or deploy failed.\n\nJob:     ${env.JOB_NAME}\nBranch:  ${env.BRANCH_NAME}\nBuild:   #${env.BUILD_NUMBER}\nURL:     ${env.BUILD_URL}\nConsole: ${env.BUILD_URL}console\n\nJenkins"
                        )
                    } catch (err) {
                        echo "notification not sent: ${err.message}"
                    }
                }
            }
            always { archiveArtifacts artifacts: 'service-outcomes/*.json,service-outcomes/*.tsv', allowEmptyArchive: true }
        }
    }
}
return this
