// This is the Example production stage for the five Loreon Pay Jenkinsfiles.
// Copy this complete stage inside the existing stages block, after the staging
// example. It is not executed from this example file.
// Add disableRestartFromStage() to the pipeline options. Follow HANDOVER.md to
// grant access and test before use. Once copied into a job, this stage runs
// automatically after staging on subsequent builds.
// This example permits no vulnerability exceptions.
stage('Scan and deploy production') {
    steps {
        script {
            if (!env.STAGING_VERIFIED_IMAGE ||
                env.STAGING_VERIFIED_IMAGE != env.PROMOTION_IMAGE) {
                error('Production blocked: this build must first verify the same image in staging-QA.')
            }
        }

        sh '''
            set +x
            set -eu
            umask 077
            scan_dir="$(mktemp -d)"
            trap 'rm -rf "$scan_dir"' EXIT

            # Validate the production configuration for this application.
            kubectl kustomize infra/production/kubernetes/apps/workloads > "$scan_dir/workloads.yaml"
            /opt/checkov/bin/python infra/shared/kubernetes/apps/prepare_service_scan.py \
                "$SERVICE" "$scan_dir/workloads.yaml" \
                infra/production/kubernetes/apps/catalog-secret-access.yaml \
                infra/production/kubernetes/apps/application-secret-access.yaml \
                > "$scan_dir/service.yaml"
            checkov -f "$scan_dir/service.yaml" --framework kubernetes --quiet
            kube-linter lint "$scan_dir/service.yaml"

            # Scan the exact published digest for the amd64 application nodes.
            # Do not reuse the local-image report or silently ignore findings.
            rm -f trivy-production-image-report.json
            printf '{}\\n' > trivy-production-config.yaml
            unset TRIVY_CONFIG TRIVY_IGNORE_POLICY TRIVY_IGNORE_UNFIXED \
                TRIVY_IGNORE_STATUS TRIVY_SKIP_DIRS TRIVY_SKIP_FILES TRIVY_VEX
            trivy image --config trivy-production-config.yaml \
                --image-src remote --platform linux/amd64 --scanners vuln --pkg-types os,library \
                --severity HIGH,CRITICAL --exit-code 0 --ignorefile /dev/null \
                --ignore-policy '' --ignore-unfixed=false --format json \
                --output trivy-production-image-report.json "$PROMOTION_IMAGE"
        '''
        archiveArtifacts artifacts: 'trivy-production-image-report.json', fingerprint: true

        script {
            def reportStatus = sh(returnStatus: true, script: '''
                /opt/checkov/bin/python -c '
import json, os, sys
with open("trivy-production-image-report.json", encoding="utf-8") as source:
    report = json.load(source)
if (not isinstance(report, dict) or report.get("SchemaVersion") != 2 or
        report.get("ArtifactType") != "container_image" or
        report.get("ArtifactName") != os.environ["PROMOTION_IMAGE"] or
        not isinstance(report.get("Results"), list) or not report["Results"]):
    sys.exit("Invalid or incomplete image report.")
for result in report["Results"]:
    if not isinstance(result, dict) or not isinstance(result.get("Vulnerabilities", []), list):
        sys.exit("Invalid vulnerability results.")
    for vulnerability in result.get("Vulnerabilities", []):
        if not isinstance(vulnerability, dict) or vulnerability.get("Severity") not in (
                "UNKNOWN", "LOW", "MEDIUM", "HIGH", "CRITICAL"):
            sys.exit("Invalid vulnerability severity.")
        if vulnerability["Severity"] in ("HIGH", "CRITICAL"):
            sys.exit(42)
'
            ''')
            if (reportStatus == 42) {
                error('Production blocked: HIGH or CRITICAL vulnerabilities were found.')
            }
            if (reportStatus != 0) {
                error('Production blocked: the image report could not be evaluated.')
            }

        }

        sh '''
            set +x
            set -eu
            umask 077
            deploy_dir="$(mktemp -d)"
            trap 'rm -rf "$deploy_dir"' EXIT

            kubectl kustomize infra/production/kubernetes/apps/workloads > "$deploy_dir/workloads.yaml"
            awk -v name="$SERVICE" '
                /^---[[:space:]]*$/ {
                    if (deployment && service) {printf "%s", doc; count++}
                    doc=""; deployment=0; service=0; next
                }
                {doc=doc $0 "\\n"}
                /^kind: Deployment[[:space:]]*$/ {deployment=1}
                $0 == "  name: " name {service=1}
                END {if (deployment && service) {printf "%s", doc; count++}; if (count != 1) exit 1}
            ' "$deploy_dir/workloads.yaml" > "$deploy_dir/deployment.yaml"

            export KUBECONFIG="$deploy_dir/kubeconfig"
            aws eks update-kubeconfig --region eu-west-1 --name loreon-pay \
                --kubeconfig "$KUBECONFIG"

            # Confirm staging still uses the image verified in this build.
            staging_image=$(kubectl -n staging-qa get "deployment/$SERVICE" \
                -o jsonpath='{.spec.template.spec.containers[0].image}')
            [ "$staging_image" = "$PROMOTION_IMAGE" ] || {
                echo "Staging no longer uses the verified image; stop and review."
                exit 1
            }

            # Update the image and production pod settings together.
            uid=$(kubectl -n production get "deployment/$SERVICE" -o jsonpath='{.metadata.uid}')
            before=$(kubectl -n production get "deployment/$SERVICE" -o jsonpath='{.spec.template}')
            desired=$(kubectl set image --local -f "$deploy_dir/deployment.yaml" "$SERVICE=$PROMOTION_IMAGE" \
                -o jsonpath='{.spec.template}')
            printf '[{"op":"test","path":"/metadata/uid","value":"%s"},{"op":"test","path":"/spec/template","value":%s},{"op":"replace","path":"/spec/template","value":%s}]\\n' \
                "$uid" "$before" "$desired" > "$deploy_dir/patch.json"
            kubectl -n production patch "deployment/$SERVICE" --type=json \
                --dry-run=server --patch-file "$deploy_dir/patch.json"
            after=$(kubectl -n production patch "deployment/$SERVICE" --type=json \
                --patch-file "$deploy_dir/patch.json" -o jsonpath='{.spec.template}') || {
                    echo "Could not confirm the update; inspect the Deployment before retrying."
                    exit 1
                }

            if kubectl -n production rollout status "deployment/$SERVICE" --timeout=300s &&
               [ "$(kubectl -n production get "deployment/$SERVICE" -o jsonpath='{.spec.template.spec.containers[0].image}')" = "$PROMOTION_IMAGE" ] &&
               [ "$(kubectl -n production get "deployment/$SERVICE" -o jsonpath='{.spec.template}')" = "$after" ]; then
                echo "production/$SERVICE is ready with the verified image."
            else
                echo "Production verification failed."
                current=$(kubectl -n production get "deployment/$SERVICE" -o jsonpath='{.spec.template}') || {
                    echo "Could not inspect the Deployment; check it before retrying."
                    exit 1
                }
                current_uid=$(kubectl -n production get "deployment/$SERVICE" -o jsonpath='{.metadata.uid}')
                if [ "$uid" = "$current_uid" ] && [ "$before" != "$after" ] && [ "$after" = "$current" ]; then
                    kubectl -n production rollout undo "deployment/$SERVICE" &&
                        kubectl -n production rollout status "deployment/$SERVICE" --timeout=300s ||
                        echo "Rollback could not be verified; inspect the Deployment."
                else
                    echo "No change to undo, or a separate change occurred; inspect the Deployment."
                fi
                exit 1
            fi
        '''
    }
}
