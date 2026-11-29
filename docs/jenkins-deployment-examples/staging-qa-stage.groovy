// This is the Example staging-QA stage for the five Loreon Pay Jenkinsfiles.
// Copy this complete stage inside the existing stages block, after the dev
// "Deploy and verify" stage. It is not executed from this example file.
// Add disableRestartFromStage() to the pipeline options, as described in
// HANDOVER.md. Once copied into a job, this stage runs on subsequent builds.
// The current job must provide SERVICE, IMAGE_OWNER, SOURCE_SHA, the Trivy scan
// status and release-images.txt. Grant only the required staging permissions.
stage('Deploy and verify staging-QA') {
    steps {
        script {
            env.STAGING_VERIFIED_IMAGE = ''
            if (!(env.TRIVY_SCAN_STATUS in ['CLEAR', 'FINDINGS'])) {
                error('Staging deployment blocked: the release scan did not complete.')
            }

            // Use exactly the digest recorded by this application's build.
            env.PROMOTION_IMAGE = sh(returnStdout: true, script: '''
                set +x
                set -eu
                grep -Fx "commit=$SOURCE_SHA" release-images.txt >/dev/null
                image=$(awk -F= -v name="$SERVICE" '
                    $1 == name { count++; image=$2 }
                    END { if (count != 1) exit 1; print image }
                ' release-images.txt)
                case "$image" in
                    "$IMAGE_OWNER/loreon-pay-$SERVICE"@sha256:*) ;;
                    *) echo "Unexpected release image." >&2; exit 1 ;;
                esac
                printf '%s\\n' "$image" | grep -Eq '@sha256:[0-9a-f]{64}$'
                printf '%s\\n' "$image"
            ''').trim()
        }

        sh '''
            set +x
            set -eu
            umask 077
            deploy_dir="$(mktemp -d)"
            trap 'rm -rf "$deploy_dir"' EXIT

            # Scan the staging configuration for this application.
            kubectl kustomize infra/staging-qa/kubernetes/apps/workloads > "$deploy_dir/workloads.yaml"
            /opt/checkov/bin/python infra/shared/kubernetes/apps/prepare_service_scan.py \
                "$SERVICE" "$deploy_dir/workloads.yaml" \
                infra/staging-qa/kubernetes/apps/catalog-secret-access.yaml \
                infra/staging-qa/kubernetes/apps/application-secret-access.yaml \
                > "$deploy_dir/service.yaml"
            checkov -f "$deploy_dir/service.yaml" --framework kubernetes --quiet
            kube-linter lint "$deploy_dir/service.yaml"

            # Extract this application's Deployment from the staging overlay.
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

            # Update the image and the staging pod settings together.
            uid=$(kubectl -n staging-qa get "deployment/$SERVICE" -o jsonpath='{.metadata.uid}')
            before=$(kubectl -n staging-qa get "deployment/$SERVICE" -o jsonpath='{.spec.template}')
            desired=$(kubectl set image --local -f "$deploy_dir/deployment.yaml" "$SERVICE=$PROMOTION_IMAGE" \
                -o jsonpath='{.spec.template}')
            printf '[{"op":"test","path":"/metadata/uid","value":"%s"},{"op":"test","path":"/spec/template","value":%s},{"op":"replace","path":"/spec/template","value":%s}]\\n' \
                "$uid" "$before" "$desired" > "$deploy_dir/patch.json"
            kubectl -n staging-qa patch "deployment/$SERVICE" --type=json \
                --dry-run=server --patch-file "$deploy_dir/patch.json"
            after=$(kubectl -n staging-qa patch "deployment/$SERVICE" --type=json \
                --patch-file "$deploy_dir/patch.json" -o jsonpath='{.spec.template}') || {
                    echo "Could not confirm the update; inspect the Deployment before retrying."
                    exit 1
                }

            if kubectl -n staging-qa rollout status "deployment/$SERVICE" --timeout=300s &&
               [ "$(kubectl -n staging-qa get "deployment/$SERVICE" -o jsonpath='{.spec.template.spec.containers[0].image}')" = "$PROMOTION_IMAGE" ] &&
               [ "$(kubectl -n staging-qa get "deployment/$SERVICE" -o jsonpath='{.spec.template}')" = "$after" ]; then
                echo "staging-qa/$SERVICE is ready with the recorded image."
            else
                echo "Staging verification failed."
                current=$(kubectl -n staging-qa get "deployment/$SERVICE" -o jsonpath='{.spec.template}') || {
                    echo "Could not inspect the Deployment; check it before retrying."
                    exit 1
                }
                current_uid=$(kubectl -n staging-qa get "deployment/$SERVICE" -o jsonpath='{.metadata.uid}')
                if [ "$uid" = "$current_uid" ] && [ "$before" != "$after" ] && [ "$after" = "$current" ]; then
                    kubectl -n staging-qa rollout undo "deployment/$SERVICE" &&
                        kubectl -n staging-qa rollout status "deployment/$SERVICE" --timeout=300s ||
                        echo "Rollback could not be verified; inspect the Deployment."
                else
                    echo "No change to undo, or a separate change occurred; inspect the Deployment."
                fi
                exit 1
            fi
        '''

        script {
            // A successful rollout is required before production deployment.
            env.STAGING_VERIFIED_IMAGE = env.PROMOTION_IMAGE
        }
    }
}
