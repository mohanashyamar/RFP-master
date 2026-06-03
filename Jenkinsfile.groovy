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
                                sh """
                                    /kaniko/executor \
                                        --context . \
                                        --dockerfile docker/api/Dockerfile \
                                        --destination ${env.Image_version} \
                                        --build-arg JAR_VERSION=${env.Image_version} \
                                        --cache=true \
                                        --skip-tls-verify
                                """
                                }
                                else if(params.Component == "ui"){
                                sh """
                                    /kaniko/executor \
                                        --context . \
                                        --dockerfile docker/ui/Dockerfile \
                                        --destination ${env.Image_version} \
                                        --build-arg JAR_VERSION=${env.Image_version} \
                                        --cache=true \
                                        --skip-tls-verify
                                """
                                }
                                else if(params.Component == "bge"){
                                    sh """
                                    /kaniko/executor \
                                        --context . \
                                        --dockerfile docker/model-server/bge/Dockerfile \
                                        --destination ${env.Image_version} \
                                        --build-arg JAR_VERSION=${env.Image_version} \
                                        --cache=true \
                                        --skip-tls-verify
                                """
                                }
                                else if(params.Component == "jina"){
                                    sh """
                                    /kaniko/executor \
                                        --context . \
                                        --dockerfile docker/model-server/jina/Dockerfile \
                                        --destination ${env.Image_version} \
                                        --build-arg JAR_VERSION=${env.Image_version} \
                                        --cache=true \
                                        --skip-tls-verify
                                """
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
            
           stage('Scan') {
				environment {
					sonarproject="Smart-Documentation_${params.Component}"
					sqabortPipeline="false"
					repo="${params.Component}"
					imagename="${params.Component}_Release-2606_b$BUILD_NUMBER"
					trivy_directory="${params.Component}/product"
				
				}
				steps {
				container('build'){
				script {
                    if (params.Component == 'Customcomponent') {
                        echo "Skipping Trivy for Customcomponent"
                        trivy_status = "skipped"
                        return
                    }
					def containerId = "${imagename}"
                            def outputFile = "${WORKSPACE}/${params.Component}_Release-2606_b$BUILD_NUMBER-trivy_report.html"
                            def htmlContent = generatePipelineReportHtml(stageData, meta, security)
                            def failedNames = []
                            stageData.each { s ->
                                if (s.status in ['FAILED','UNSTABLE']) failedNames.add("S${s.num}: ${s.name}")
                            }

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
                            sh "mkdir -p /app/maven/trivyreport/${params.Component}/product || true"
					        sh "cp -r ${WORKSPACE}/${params.Component}_Release-2606_b$BUILD_NUMBER-trivy_report.html /app/maven/trivyreport/${trivy_directory}/${params.Component}_Release-2606_b$BUILD_NUMBER-trivy_report.html"
                            sh "cp -r ${WORKSPACE}/${params.Component}_Release-2606_b$BUILD_NUMBER-trivy_report.html ${WORKSPACE}/${sonarproject}_trivy_report.html || true"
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

                        writeFile file: '${params.Component}_Release-2606_b$BUILD_NUMBER-trivy_report.html', text: (htmlContent ?: 'No vulnerabilities')
                                        archiveArtifacts artifacts: '${params.Component}_Release-2606_b$BUILD_NUMBER-trivy_report.html', allowEmptyArchive: true

                }
				}
			}
            }
        }
    
    }
@NonCPS
def generatePipelineReportHtml(List stageData, Map meta, Map security) {

    // ── Status tokens ─────────────────────────────────────────────────────────
    // fg/bg = text colour / light row tint   badgeBg/badgeFg = solid badge colours
    Closure sc = { String s ->
        switch (s) {
            case 'PASSED':   return [fg:'#1daf56', bg:'#eafbea', icon:'&#10004;', badgeBg:'#1daf56', badgeFg:'#ffffff']
            case 'FAILED':   return [fg:'#e5000f', bg:'#fff0f0', icon:'&#10008;', badgeBg:'#e5000f', badgeFg:'#ffffff']
            case 'UNSTABLE': return [fg:'#f89820', bg:'#fff8e1', icon:'!',        badgeBg:'#f89820', badgeFg:'#ffffff']
            case 'SKIPPED':  return [fg:'#9e9e9e', bg:'#f5f5f5', icon:'&raquo;', badgeBg:'#bdbdbd', badgeFg:'#ffffff']
            case 'EXECUTED': return [fg:'#1565c0', bg:'#e3f2fd', icon:'&#8617;', badgeBg:'#1565c0', badgeFg:'#ffffff']
            default:         return [fg:'#9e9e9e', bg:'#fafafa', icon:'&#9675;', badgeBg:'#e0e0e0', badgeFg:'#aaaaaa']
        }
    }

    def ok = meta.overallStatus in ['SUCCESS','PASSED']
    def oc = ok ? '#1daf56' : (meta.overallStatus == 'FAILURE' ? '#e5000f' : '#f89820')
    def oi = ok ? '&#10004;' : '&#10008;'

    def nPass = stageData.count { it.status == 'PASSED'   }
    def nFail = stageData.count { it.status == 'FAILED'   }
    def nUnst = stageData.count { it.status == 'UNSTABLE' }
    def nSkip = stageData.count { it.status in ['SKIPPED','NOT_RUN'] }
    def total = stageData.size()

    // ── Failed / Unstable stages callout (shown only when pipeline is not clean)
    def failedCallout = ''
    if (nFail > 0 || nUnst > 0) {
        def items = stageData.findAll { it.status in ['FAILED','UNSTABLE'] }.collect { s ->
            def c = sc(s.status)
            """<font face="Arial" size="2" color="${c.fg}"><b>${c.icon}&nbsp;S${s.num}: ${s.name}&nbsp;&nbsp;(${s.status})</b></font>"""
        }.join('&nbsp;&nbsp;<font color="#cccccc">|</font>&nbsp;&nbsp;')
        failedCallout = """
<!-- ════ FAILED-STAGES CALLOUT ═════════════════════════════════════════════ -->
<tr><td height="8" bgcolor="#f5f7fa"></td></tr>
<tr><td>
  <table width="98%" align="center" bgcolor="#fff5f5" cellpadding="0" cellspacing="0" border="1" bordercolor="#e5000f">
    <tr><td height="10"></td></tr>
    <tr>
      <td width="14"></td>
      <td height="28" valign="middle">
        <font face="Arial" size="1" color="#e5000f"><b>&#9888;&nbsp;ATTENTION &mdash; the following stage(s) did not pass:&nbsp;&nbsp;</b></font>
        ${items}
      </td>
      <td width="14"></td>
    </tr>
    <tr><td height="10"></td></tr>
  </table>
</td></tr>"""
    }

    // ── Progress bar (table cells with bgcolor widths) ─────────────────────
    def pbCells = []
    if (nPass > 0) pbCells << [bg:'#1daf56', w:(int)(nPass * 100 / total)]
    if (nFail > 0) pbCells << [bg:'#e5000f', w:(int)(nFail * 100 / total)]
    if (nUnst > 0) pbCells << [bg:'#f89820', w:(int)(nUnst * 100 / total)]
    if (nSkip > 0) pbCells << [bg:'#bdbdbd', w:(int)(nSkip * 100 / total)]
    def sumW = 0; pbCells.each { sumW += it.w }
    def progressBar = pbCells.collect { b ->
        """<td width="${b.w}%" bgcolor="${b.bg}" height="6"></td>"""
    }.join('') + (sumW < 100 ? """<td width="${100 - sumW}%" bgcolor="#e8edf3" height="6"></td>""" : '')

    // ── Graph: stage nodes (table cells) ──────────────────────────────────
    def graphParts = []

    // Start terminal
    graphParts << """<td align="center" valign="bottom" width="44">
      <font face="Arial" size="1" color="#aaaaaa">Start</font><br>
      <font face="Arial" size="2" color="#cccccc">&#9675;</font>
    </td>
    <td width="22" valign="middle" align="center"><font face="Arial" size="2" color="#cccccc">&mdash;&mdash;</font></td>"""

    stageData.eachWithIndex { s, i ->
        def c = sc(s.status)
        def gt = s.gated ? '&nbsp;<font color="#f89820" size="1">&#9650;</font>' : ''
        graphParts << """<td align="center" valign="bottom" width="88">
      <font face="Arial" size="1" color="#444444">${s.name}${gt}</font><br>
      <table width="38" height="38" bgcolor="${c.badgeBg}" cellpadding="0" cellspacing="0" border="0" align="center">
        <tr><td align="center" valign="middle">
          <font face="Arial" size="3" color="${c.badgeFg}"><b>${c.icon}</b></font>
        </td></tr>
      </table>
      <br><font face="Arial" size="1" color="#888888">${s.duration}</font>
    </td>"""
        if (i < stageData.size() - 1)
            graphParts << """<td width="14" valign="middle" align="center"><font face="Arial" size="2" color="#cccccc">&mdash;</font></td>"""
    }

    // End terminal
    graphParts << """<td width="22" valign="middle" align="center"><font face="Arial" size="2" color="#cccccc">&mdash;&mdash;</font></td>
    <td align="center" valign="bottom" width="44">
      <font face="Arial" size="1" color="#aaaaaa">End</font><br>
      <font face="Arial" size="2" color="#cccccc">&#9675;</font>
    </td>"""

    def graphCells = graphParts.join('\n')

    // ── Stage list rows ────────────────────────────────────────────────────
    def stageListRows = stageData.collect { s ->
        def c   = sc(s.status)
        def gt  = s.gated ? '&nbsp;<font color="#f89820" size="1">&#9650;</font>' : ''
        def ran = s.status in ['PASSED', 'FAILED', 'UNSTABLE', 'EXECUTED']
        def ranBg  = ran ? '#e8f5e9' : '#f5f5f5'
        def ranFg  = ran ? '#1daf56' : '#9e9e9e'
        def ranLbl = ran ? 'YES' : 'NO'
        def rowBg  = s.status == 'FAILED' ? '#fff5f5' : '#ffffff'
        """<tr bgcolor="${rowBg}">
      <td width="6"></td>
      <td width="28" align="center" valign="middle" height="40">
        <table width="26" height="26" bgcolor="${c.badgeBg}" cellpadding="0" cellspacing="0" border="0">
          <tr><td align="center" valign="middle">
            <font face="Arial" size="2" color="${c.badgeFg}"><b>${c.icon}</b></font>
          </td></tr>
        </table>
      </td>
      <td valign="middle" align="left">
        <font face="Arial" size="2" color="#333333">${s.name}${gt}</font>
      </td>
      <td width="38" align="center" valign="middle">
        <table width="34" cellpadding="2" cellspacing="0" border="0" bgcolor="${ranBg}">
          <tr><td align="center">
            <font face="Arial" size="1" color="${ranFg}"><b>${ranLbl}</b></font>
          </td></tr>
        </table>
      </td>
      <td width="46" align="right" valign="middle">
        <font face="Arial" size="1" color="#888888">${s.duration}</font>&nbsp;
      </td>
    </tr>
    <tr><td colspan="5" bgcolor="#f0f0f0" height="1"></td></tr>"""
    }.join('\n')

    // ── Security rows ──────────────────────────────────────────────────────
    def si = { String v -> (v && (v ==~ /\d+/)) ? v.toInteger() : -1 }
    def secData = [
        [label:'Critical',           val:security.critical,        tool:'Trivy',       alert:si(security.critical?.toString())      > 0],
        [label:'High',               val:security.high,            tool:'Trivy',       alert:si(security.high?.toString())          > 0],
        [label:'Medium',             val:security.medium,          tool:'Trivy',       alert:false],
        [label:'Low',                val:security.low,             tool:'Trivy',       alert:false],
        [label:'Go Vulnerabilities', val:security.govulnFindings,  tool:'govulncheck', alert:si(security.govulnFindings?.toString()) > 0],
        [label:'SAST Errors',        val:security.semgrepErrors,   tool:'Semgrep',     alert:si(security.semgrepErrors?.toString())  > 0],
        [label:'SAST Warnings',      val:security.semgrepWarnings, tool:'Semgrep',     alert:false],
        [label:'Files Scanned',      val:security.semgrepFiles,    tool:'Semgrep',     alert:false]
    ]
    def secRows = secData.collect { r ->
        def v    = r.val?.toString() ?: 'N/A'
        def vInt = si(v)
        def vFg  = r.alert ? '#e5000f' : (vInt == 0 ? '#1daf56' : '#333333')
        def rowBg = r.alert ? '#fff5f5' : '#ffffff'
        def dot  = r.alert ? '<font color="#e5000f">&#9679;</font>' : '<font color="#1daf56">&#9679;</font>'
        """<tr bgcolor="${rowBg}">
      <td valign="middle" height="36">&nbsp;<font face="Arial" size="2" color="#333333">${r.label}</font></td>
      <td align="center" width="80"><font face="Arial" size="4" color="${vFg}"><b>${v}</b></font></td>
      <td><font face="Arial" size="1" color="#888888">${r.tool}</font></td>
      <td align="center" width="54">${dot}</td>
    </tr>
    <tr><td colspan="4" bgcolor="#f0f4f8" height="1"></td></tr>"""
    }.join('\n')

    // ── Stage detail rows ──────────────────────────────────────────────────
    def detailRows = stageData.collect { s ->
        def c  = sc(s.status)
        def bg = s.status == 'FAILED' ? '#fff5f5' : (s.status == 'SKIPPED' ? '#fafafa' : '#ffffff')
        def gt = s.gated
            ? "<font face=\"Arial\" size=\"1\" color=\"#f89820\">&#9650;&nbsp;${s.gateRule}</font>"
            : '<font color="#cccccc">&#8212;</font>'
        """<tr bgcolor="${bg}">
      <td valign="middle" height="36" width="160">&nbsp;<font face="Arial" size="2" color="#1d3649"><b>${s.name}</b></font></td>
      <td align="center" width="110">
        <table cellpadding="3" cellspacing="0" border="0" bgcolor="${c.badgeBg}" align="center">
          <tr><td align="center"><font face="Arial" size="1" color="${c.badgeFg}"><b>${c.icon}&nbsp;${s.status}</b></font></td></tr>
        </table>
      </td>
      <td width="80"><font face="Courier New,Courier" size="2" color="#555555">&nbsp;${s.duration}</font></td>
      <td><font face="Arial" size="2" color="#555555">${s.detail}</font></td>
      <td width="220">${gt}</td>
    </tr>
    <tr><td colspan="5" bgcolor="#f0f4f8" height="1"></td></tr>"""
    }.join('\n')

    // ── Quality gate rows ──────────────────────────────────────────────────
    def gateRows = stageData.findAll { it.gated }.collect { s ->
        def c = sc(s.status)
        def result = s.status == 'PASSED'   ? '<font color="#1daf56"><b>&#10004; Gate Cleared</b></font>'
                   : s.status == 'FAILED'   ? '<font color="#e5000f"><b>&#10008; Gate Triggered</b></font>'
                   : s.status == 'UNSTABLE' ? '<font color="#f89820"><b>&#9888; Unstable</b></font>'
                   : '<font color="#9e9e9e">&#8212; Not reached</font>'
        """<tr bgcolor="#ffffff">
      <td valign="middle" height="36" width="200">&nbsp;<font face="Arial" size="2" color="#1d3649"><b>Stage ${s.num}: ${s.name}</b></font></td>
      <td align="center" width="110">
        <table cellpadding="3" cellspacing="0" border="0" bgcolor="${c.badgeBg}" align="center">
          <tr><td align="center"><font face="Arial" size="1" color="${c.badgeFg}"><b>${c.icon}&nbsp;${s.status}</b></font></td></tr>
        </table>
      </td>
      <td width="160"><font face="Arial" size="2">${result}</font></td>
      <td><font face="Arial" size="2" color="#555555">${s.gateRule}</font></td>
      <td><font face="Arial" size="2" color="#555555">${s.detail}</font></td>
    </tr>
    <tr><td colspan="5" bgcolor="#f0f4f8" height="1"></td></tr>"""
    }.join('\n')

    // ── Assemble HTML (NO style="" anywhere — pure HTML attributes) ────────
    return """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <title>(${meta.buildNumber}) ${meta.component} &mdash; Pipeline Overview</title>
</head>
<body bgcolor="#f5f7fa" marginwidth="0" marginheight="0">
<table width="100%" cellpadding="0" cellspacing="0" border="0">

<!-- ════ TOP NAV ════════════════════════════════════════════════════════════ -->
<tr><td bgcolor="#1d3649" height="42" align="left">
  &nbsp;&nbsp;&nbsp;
  <font face="Arial" size="2" color="#888888">Jenkins</font>
  <font face="Arial" size="2" color="#555555">&nbsp;/&nbsp;</font>
  <font face="Arial" size="2" color="#888888">G9</font>
  <font face="Arial" size="2" color="#555555">&nbsp;/&nbsp;</font>
  <font face="Arial" size="2" color="#888888">${env.COMPONENT}</font>
  <font face="Arial" size="2" color="#555555">&nbsp;/&nbsp;</font>
  <font face="Arial" size="2" color="#888888">(${meta.buildNumber}) ${meta.component}</font>
  <font face="Arial" size="2" color="#555555">&nbsp;/&nbsp;</font>
  <font face="Arial" size="2" color="#ffffff"><b>Pipeline Overview</b></font>
</td></tr>

<!-- ════ BUILD HEADER ═══════════════════════════════════════════════════════ -->
<tr><td bgcolor="#ffffff">
  <table width="100%" cellpadding="0" cellspacing="0" border="0">
    <tr><td height="14" colspan="4"></td></tr>
    <tr valign="middle">
      <td width="18"></td>
      <td width="38" align="center" valign="middle">
        <table width="38" height="38" bgcolor="${oc}" cellpadding="0" cellspacing="0" border="0">
          <tr><td align="center" valign="middle">
            <font face="Arial" size="4" color="#ffffff"><b>${oi}</b></font>
          </td></tr>
        </table>
      </td>
      <td valign="middle">&nbsp;&nbsp;
        <font face="Arial" size="5" color="#1d3649"><b>(${meta.buildNumber}) ${meta.component}</b></font>
        &nbsp;&nbsp;&nbsp;
        <a href="${meta.buildUrl}"><font face="Arial" size="2" color="#1d6fb5">&#8599;&nbsp;Open Build</font></a>
      </td>
      <td width="18"></td>
    </tr>
    <tr><td height="8" colspan="4"></td></tr>
    <tr>
      <td width="18"></td>
      <td colspan="2">
        <font face="Arial" size="2" color="#6d7580">
          Manually run by <b>${env.BUILD_USER}</b>
          &nbsp;&bull;&nbsp;Took&nbsp;<b>${meta.duration}</b>
          &nbsp;&bull;&nbsp;${meta.date}
          &nbsp;&bull;&nbsp;${meta.environment}
          &nbsp;&bull;&nbsp;Release:&nbsp;<b>${meta.release}</b>
          &nbsp;&bull;&nbsp;Branch:&nbsp;<b>${meta.branch}</b>
          &nbsp;&bull;&nbsp;Namespace:&nbsp;<b>${meta.namespace}</b>
        </font>
        <br>
        <font face="Arial" size="2" color="${oc}">
          <b>C:${security.critical ?: '?'} &nbsp;H:${security.high ?: '?'} &nbsp;M:${security.medium ?: '?'} &nbsp;L:${security.low ?: '?'} &nbsp;&nbsp;|&nbsp;&nbsp; ${meta.overallStatus}</b>
        </font>
      </td>
      <td width="18"></td>
    </tr>
    <tr><td height="14" colspan="4"></td></tr>
  </table>
</td></tr>
<tr><td bgcolor="#e4e8ef" height="1"></td></tr>

<!-- ════ SPACER ════════════════════════════════════════════════════════════ -->
<tr><td height="14" bgcolor="#f5f7fa"></td></tr>

${failedCallout}
<!-- ════ GRAPH ══════════════════════════════════════════════════════════════ -->
<tr><td>
  <table width="98%" align="center" bgcolor="#ffffff" cellpadding="0" cellspacing="0" border="1" bordercolor="#e4e8ef">
    <tr bgcolor="#f8f9fb">
      <td height="40" align="left">&nbsp;&nbsp;
        <font face="Arial" size="3" color="#1d3649"><b>Graph</b></font>
        &nbsp;&nbsp;
        <font face="Arial" size="1" color="#aaaaaa">&#9650;&nbsp;=&nbsp;quality gate</font>
      </td>
    </tr>
    <tr>
      <td>
        <table width="100%" cellpadding="0" cellspacing="0" border="0" height="6">
          <tr>${progressBar}</tr>
        </table>
      </td>
    </tr>
    <tr><td align="left" height="90" bgcolor="#ffffff">
      <table cellpadding="6" cellspacing="0" border="0" align="left">
        <tr valign="bottom">
          ${graphCells}
        </tr>
      </table>
    </td></tr>
  </table>
</td></tr>

<!-- ════ SPACER ════════════════════════════════════════════════════════════ -->
<tr><td height="14" bgcolor="#f5f7fa"></td></tr>

<!-- ════ STAGE LIST + SECURITY ══════════════════════════════════════════════ -->
<tr><td>
  <table width="98%" align="center" cellpadding="0" cellspacing="10" border="0">
    <tr valign="top">

      <!-- Stage list sidebar -->
      <td width="282">
        <table width="282" bgcolor="#ffffff" cellpadding="0" cellspacing="0" border="1" bordercolor="#e4e8ef">
          <tr bgcolor="#f8f9fb">
            <td colspan="5" height="38" align="left">&nbsp;&nbsp;
              <font face="Arial" size="2" color="#1d3649"><b>Stages</b></font>
              &nbsp;&nbsp;
              <font face="Arial" size="2" color="#1daf56"><b>${nPass}&nbsp;&#10004;</b></font>
              &nbsp;
              <font face="Arial" size="2" color="#e5000f"><b>${nFail}&nbsp;&#10008;</b></font>
              &nbsp;
              <font face="Arial" size="2" color="#9e9e9e">${nSkip}&nbsp;&raquo;</font>
            </td>
          </tr>
          ${stageListRows}
        </table>
      </td>

      <!-- Security panel -->
      <td>
        <table width="100%" bgcolor="#ffffff" cellpadding="0" cellspacing="0" border="1" bordercolor="#e4e8ef">
          <tr bgcolor="#f8f9fb">
            <td colspan="4" height="40">&nbsp;&nbsp;
              <font face="Arial" size="3" color="#1d3649"><b>Security Scan Results</b></font>
              &nbsp;&nbsp;
              <font face="Arial" size="1" color="#aaaaaa">Trivy &bull; Semgrep SAST &bull; govulncheck</font>
            </td>
          </tr>
          <tr bgcolor="#f8f9fb">
            <th align="left"><font face="Arial" size="1" color="#6d7580">&nbsp;METRIC</font></th>
            <th align="center" width="80"><font face="Arial" size="1" color="#6d7580">COUNT</font></th>
            <th align="left"><font face="Arial" size="1" color="#6d7580">TOOL</font></th>
            <th align="center" width="54"><font face="Arial" size="1" color="#6d7580">STATUS</font></th>
          </tr>
          <tr><td colspan="4" bgcolor="#e8edf3" height="1"></td></tr>
          ${secRows}
        </table>
      </td>
    </tr>
  </table>
</td></tr>

<!-- ════ SPACER ════════════════════════════════════════════════════════════ -->
<tr><td height="4" bgcolor="#f5f7fa"></td></tr>

<!-- ════ STAGE EXECUTION DETAILS ════════════════════════════════════════════ -->
<tr><td>
  <table width="98%" align="center" bgcolor="#ffffff" cellpadding="0" cellspacing="0" border="1" bordercolor="#e4e8ef">
    <tr bgcolor="#f8f9fb">
      <td colspan="5" height="40" align="left">&nbsp;&nbsp;
        <font face="Arial" size="3" color="#1d3649"><b>Stage Execution Details</b></font>
        &nbsp;&nbsp;
        <font face="Arial" size="1" color="#aaaaaa">${total} stages &bull; ${meta.duration} total</font>
      </td>
    </tr>
    <tr bgcolor="#f8f9fb">
      <th align="left" width="160"><font face="Arial" size="1" color="#6d7580">&nbsp;STAGE</font></th>
      <th align="center" width="110"><font face="Arial" size="1" color="#6d7580">STATUS</font></th>
      <th align="left" width="80"><font face="Arial" size="1" color="#6d7580">&nbsp;DURATION</font></th>
      <th align="left"><font face="Arial" size="1" color="#6d7580">DETAILS</font></th>
      <th align="left" width="220"><font face="Arial" size="1" color="#6d7580">GATE RULE</font></th>
    </tr>
    <tr><td colspan="5" bgcolor="#e8edf3" height="1"></td></tr>
    ${detailRows}
  </table>
</td></tr>

<!-- ════ SPACER ════════════════════════════════════════════════════════════ -->
<tr><td height="14" bgcolor="#f5f7fa"></td></tr>

<!-- ════ QUALITY GATES ══════════════════════════════════════════════════════ -->
<tr><td>
  <table width="98%" align="center" bgcolor="#ffffff" cellpadding="0" cellspacing="0" border="1" bordercolor="#e4e8ef">
    <tr bgcolor="#f8f9fb">
      <td colspan="5" height="40" align="left">&nbsp;&nbsp;
        <font face="Arial" size="3" color="#1d3649"><b>Quality Gates</b></font>
        &nbsp;&nbsp;
        <font face="Arial" size="1" color="#aaaaaa">3 automated gates</font>
      </td>
    </tr>
    <tr bgcolor="#f8f9fb">
      <th align="left" width="200"><font face="Arial" size="1" color="#6d7580">&nbsp;STAGE</font></th>
      <th align="center" width="110"><font face="Arial" size="1" color="#6d7580">STATUS</font></th>
      <th align="left" width="160"><font face="Arial" size="1" color="#6d7580">RESULT</font></th>
      <th align="left"><font face="Arial" size="1" color="#6d7580">CONDITION</font></th>
      <th align="left" width="200"><font face="Arial" size="1" color="#6d7580">DETAILS</font></th>
    </tr>
    <tr><td colspan="5" bgcolor="#e8edf3" height="1"></td></tr>
    ${gateRows}
  </table>
</td></tr>

<!-- ════ SPACER ════════════════════════════════════════════════════════════ -->
<tr><td height="14" bgcolor="#f5f7fa"></td></tr>

<!-- ════ FOOTER ════════════════════════════════════════════════════════════ -->
<tr><td bgcolor="#e4e8ef" height="1"></td></tr>
<tr bgcolor="#ffffff">
  <td>
    <table width="100%" cellpadding="0" cellspacing="0" border="0">
      <tr>
        <td height="40" align="left">&nbsp;&nbsp;
          <font face="Arial" size="1" color="#aaaaaa">
            Generated by Jenkins CI/CD &bull; ${meta.component} &bull; Build #${meta.buildNumber} &bull; ${meta.date}
          </font>
        </td>
        <td align="right">&nbsp;&nbsp;
          <a href="${meta.buildUrl}">
            <font face="Arial" size="2" color="#1d6fb5">View Jenkins Build &#8599;</font>
          </a>
          &nbsp;&nbsp;
        </td>
      </tr>
    </table>
  </td>
</tr>

</table>
</body>
</html>"""
}