pipeline {
    options {
        buildDiscarder(logRotator(numToKeepStr: '200', artifactNumToKeepStr: '200'))
    }
    parameters {
        choice(
				choices: ["*Select the component","api","ui","bge","jina"], 
				description: '',
				name: 'Component'
			)
    }

        agent {
        kubernetes {
            podRetention never()
            showRawYaml  false
            yaml"""
apiVersion: v1
kind: Pod
metadata:
  labels:
    jenkins/jenkins-jenkins-agent: "true"
spec:
  imagePullSecrets:
    - name: ecrcred
  containers:
    - name: build
      image: 953432264391.dkr.ecr.us-east-1.amazonaws.com/library/jenkins-ha:v3.4.5
      imagePullPolicy: Always
      command: ["cat"]
      tty: true
      resources:
        requests:
          memory: "1000Mi"
          cpu: "0.5"
        limits:
          memory: "16Gi"
          cpu: "8"
      env:
        - name: LANG
          value: en_US.UTF-8
        - name: LC_ALL
          value: en_US.UTF-8
      volumeMounts:
        - name: m2-repo
          mountPath: /app/maven
    - name: kaniko
      image: 953432264391.dkr.ecr.us-east-1.amazonaws.com/baseimage/rd:kaniko_v1.2
      command: ["/busybox/cat"]
      tty: true
      volumeMounts:
      - name: docker-config
        mountPath: /kaniko/.docker/
  volumes:
    - name: m2-repo
      persistentVolumeClaim:
        claimName: settings-claim
    - name: docker-config
      secret:
        secretName: ecrcred
            """
        }
        }
        
        stages {
            stage('Build') {
                steps {
                    dir("${params.Component}-${env.BUILD_NUMBER}") {
                        script {
                            currentBuild.displayName = "(${env.BUILD_NUMBER}) ${params.Component}"
					
                    try {
                        script {
                            withAWS(region: 'us-east-1', credentials: 'AWS-ECR-Upload-RD') {
                                container('build') {
                                sh '''
                                    aws ecr get-login-password --region us-east-1 | \
                                    docker login --username AWS --password-stdin 953432264391.dkr.ecr.us-east-1.amazonaws.com
                                '''
                                }
                                env.Image_version = "953432264391.dkr.ecr.us-east-1.amazonaws.com/${params.Component}/product:${params.Component}_Release-2606_b$BUILD_NUMBER"
                                container('kaniko') {
                                if(params.Component == "api") {
                                dir("docker/api/"){
                                sh """
                                    /kaniko/executor \
                                        --context . \
                                        --dockerfile \$(pwd)/Dockerfile \
                                        --destination ${env.Image_version} \
                                        --build-arg JAR_VERSION=${env.Image_version} \
                                        --cache=true \
                                        --skip-tls-verify
                                """
                                }
                                }
                                else if(params.Component == "ui"){
                                dir("docker/ui/"){
                                sh """
                                    /kaniko/executor \
                                        --context . \
                                        --dockerfile \$(pwd)/Dockerfile \
                                        --destination ${env.Image_version} \
                                        --build-arg JAR_VERSION=${env.Image_version} \
                                        --cache=true \
                                        --skip-tls-verify
                                """
                                }
                                }
                                else if(params.Component == "bge"){
                                dir("docker/model-server/bge/"){
                                    sh """
                                    /kaniko/executor \
                                        --context . \
                                        --dockerfile \$(pwd)/Dockerfile \
                                        --destination ${env.Image_version} \
                                        --build-arg JAR_VERSION=${env.Image_version} \
                                        --cache=true \
                                        --skip-tls-verify
                                """
                                    }
                                }
                                else if(params.Component == "jina"){
                                dir("docker/model-server/jina/"){
                                    sh """
                                    /kaniko/executor \
                                        --context . \
                                        --dockerfile \$(pwd)/Dockerfile \
                                        --destination ${env.Image_version} \
                                        --build-arg JAR_VERSION=${env.Image_version} \
                                        --cache=true \
                                        --skip-tls-verify
                                """
                                }
                                }

                                echo "✅ Image built and pushed: ${env.Image_version}"
                            }
                            container_build_status = "true"
                        }
                        }
                    
                } catch (err) {
                        error("❌ Container build failed: ${err.message}")
                    }

                    }
                }
            }
            }
            
           stage('Scan') {
				environment {
					sonarproject="Smart-Documentation_${params.Component}"
					sqabortPipeline="false"
					repo="${params.Component}"
					imagename="${params.Component}_Release-2606_b$BUILD_NUMBER"
					trivy_directory="${params.Component}/product"
                    SONAR_TOKEN = credentials('Sonarqube-Token')
				
				}
				steps {
					parallel (
					"Sonarqube": {
                    script {
                    dir("${params.Component}-${env.BUILD_NUMBER}") {
                    container('build') {
                        def sonarScannerPath = '/app/sonar-scanner/sonar-scanner-5.0.1.3006-linux/bin/sonar-scanner'
                        def sonarLangOpts = ''

                        if (params.Component == "ui") {
                            sonarLangOpts = "-Dsonar.language=js"
                        } else {
                            sonarLangOpts = "-Dsonar.language=js"
                        }

                        withSonarQubeEnv('Panther-Sonarqube') {
                            sh """
                                ${sonarScannerPath} \
                                -Dsonar.projectBaseDir=${WORKSPACE}/${params.Component}-${env.BUILD_NUMBER} \
                                -Dsonar.sources=${WORKSPACE}/${params.Component}-${env.BUILD_NUMBER} \
                                -Dsonar.sourceEncoding=UTF-8 \
                                -Dsonar.projectName=${sonarproject} \
                                -Dsonar.projectKey=${sonarproject} \
                                -Dsonar.projectVersion=1.0 \
                                -Dsonar.scm.provider=svn \
                                -Dsvnkit.http.methods=Basic,Digest,Negotiate,NTLM \
                                -Dsonar.scm.disabled=True \
                                -Dsonar.token=${SONAR_TOKEN} \
                                -Dsonar.qualitygate.wait=${sqabortPipeline} \
                                -Dsonar.qualitygate.timeout=1000 \
                                -Dsonar.ws.timeout=1000 \
                                ${sonarLangOpts}
                            """
                        }

                        withVault([
                            vaultSecrets: [[
                            path: 'ProjectImplementation/jenkins-secret/sonarqube-panther',
                            secretValues: [
                                [envVar: 'SONAR_TOKEN', vaultKey: 'token']
                            ]
                            ]]
                        ]) {
                            def rawOutput = sh(
                                script: """
                                    cp -r /app/maven/SonarQubeSummary/sonar-report.py ${WORKSPACE}/${params.Component}-${env.BUILD_NUMBER}
                                    sed -i 's/%component%/${sonarproject}/g' ${WORKSPACE}/${params.Component}-${env.BUILD_NUMBER}/sonar-report.py
                                    cd ${WORKSPACE}/${params.Component}-${env.BUILD_NUMBER}
                                    SONAR_TOKEN=${SONAR_TOKEN} python3 sonar-report.py
                                """,
                                returnStdout: true
                            ).trim()
                        sonarqube_status = "true"

                            
                        }

                    }
                
                }
                }
                },
				"Trivy": {
				container('build'){
                dir("${params.Component}-${env.BUILD_NUMBER}") {
				script {
                    if (params.Component == 'Customcomponent') {
                        echo "Skipping Trivy for Customcomponent"
                        trivy_status = "skipped"
                        return
                    }
					def containerId = "${imagename}"
                            def outputFile = "${WORKSPACE}/${params.Component}-${env.BUILD_NUMBER}/${params.Component}_Release-2606_b$BUILD_NUMBER_trivy_report.html"

                            sh """
                                trivy image \
                                --timeout 30m \
                                --format template \
                                --template "@/app/maven/templates/my_custom_template.tpl" \
                                -o "${outputFile}" \
                                --scanners vuln \
                                953432264391.dkr.ecr.us-east-1.amazonaws.com/${params.Component}/product:${params.Component}_Release-2606_b$BUILD_NUMBER
                            """
					        echo 'Image cleanup has been started...'
                            sh "mkdir -p /app/maven/trivyreport/${params.Component} || true"
					        sh "cp -r ${WORKSPACE}/${params.Component}-${env.BUILD_NUMBER}/${params.Component}_Release-2606_b$BUILD_NUMBER_trivy_report.html /app/maven/trivyreport/${trivy_directory}/${params.Component}_Release-2606_b$BUILD_NUMBER_trivy_report.html"
                            sh "cp -r ${WORKSPACE}/${params.Component}-${env.BUILD_NUMBER}/${params.Component}_Release-2606_b$BUILD_NUMBER_trivy_report.html ${WORKSPACE}/${sonarproject}_trivy_report.html || true"
							trivy_status = "true"
                        env.criticalCount = sh(script: "grep -o 'CRITICAL</td>' ${WORKSPACE}/Smart-Documentation_${params.Component}_trivy_report.html | wc -l", returnStdout: true).trim()
                        env.highCount = sh(script: "grep -o 'HIGH</td>' ${WORKSPACE}/Smart-Documentation_${params.Component}_trivy_report.html | wc -l", returnStdout: true).trim()
                        env.mediumCount = sh(script: "grep -o 'MEDIUM</td>' ${WORKSPACE}/Smart-Documentation_${params.Component}_trivy_report.html | wc -l", returnStdout: true).trim()
                        env.lowCount = sh(script: "grep -o 'LOW</td>' ${WORKSPACE}/Smart-Documentation_${params.Component}_trivy_report.html | wc -l", returnStdout: true).trim()

                        env.totalVulnerabilities = (env.criticalCount as Integer) +
                           (env.highCount as Integer) +
                           (env.mediumCount as Integer) +
                           (env.lowCount as Integer)

                        echo "Trivy Summary: ${env.criticalCount} CRITICAL, ${env.highCount} HIGH, ${env.mediumCount} MEDIUM, ${env.lowCount} LOW"

                }
				}
                
				}
			}
			)
			}
            }
        }
    
    }