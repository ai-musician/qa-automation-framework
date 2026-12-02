{{/*
Labels on every object: the standard Kubernetes ones, so `kubectl get all -l app.kubernetes.io/instance=mock-payments`
finds the whole release, plus `app`, which the Services and the tests select pods by (utils/kube.py: app=inference).
Object names stay fixed (api, inference, ...) rather than prefixed with the release name: the tests reach the
Services as http://api:5050 and http://inference:5050, and patch the Deployment named inference. So one release per
namespace.
*/}}
{{- define "mock-payments.labels" -}}
app: {{ .app }}
app.kubernetes.io/name: {{ .app }}
app.kubernetes.io/instance: {{ .root.Release.Name }}
app.kubernetes.io/part-of: mock-payments
app.kubernetes.io/managed-by: {{ .root.Release.Service }}
helm.sh/chart: {{ .root.Chart.Name }}-{{ .root.Chart.Version }}
{{- end }}

{{/* Pod annotations: a new restartToken restarts the pods on the next helm upgrade (values.yaml). */}}
{{- define "mock-payments.podAnnotations" -}}
{{- with .Values.restartToken }}
annotations:
  mock-payments/restart-token: {{ . | quote }}
{{- end }}
{{- end }}

{{/* The security settings every container here runs with: not root, no privilege escalation, a read-only disk. */}}
{{- define "mock-payments.podSecurityContext" -}}
securityContext:
  runAsNonRoot: true
  runAsUser: 10001                  # the Dockerfile's USER, as a number so that runAsNonRoot can verify it
  seccompProfile: {type: RuntimeDefault}
{{- end }}

{{- define "mock-payments.containerSecurityContext" -}}
securityContext:
  allowPrivilegeEscalation: false
  readOnlyRootFilesystem: true
  capabilities: {drop: [ALL]}
{{- end }}

{{/*
A test pod (`helm test`): runs the tests image once against a Service. Called with
dict "root" $ "name" <name> "service" <service> "command" <list> "resources" <dict> and optionally
"serviceAccount" <name> and "extraEnv" <list>.
*/}}
{{- define "mock-payments.testPod" -}}
apiVersion: v1
kind: Pod
metadata:
  name: {{ .name }}
  labels:
    {{- include "mock-payments.labels" (dict "root" .root "app" .name) | nindent 4 }}
  annotations:
    helm.sh/hook: test
    # the pod stays after the run, for its logs; the next `helm test` deletes it before starting a new one
    helm.sh/hook-delete-policy: before-hook-creation
spec:
  restartPolicy: Never              # a failed test run is a result, not something to retry
  activeDeadlineSeconds: {{ .deadline | default 900 }}
  {{- with .serviceAccount }}
  serviceAccountName: {{ . }}
  {{- end }}
  containers:
    - name: {{ .name }}
      image: {{ .root.Values.images.tests }}
      imagePullPolicy: {{ .root.Values.images.pullPolicy }}
      {{- with .command }}
      command: {{ toJson . }}
      {{- end }}
      env:
        - name: BASE_URL
          value: http://{{ .service }}:5050         # the Service: cluster DNS resolves it
        - name: API_BASE_URL
          value: http://{{ .service }}:5050
        - name: START_MOCK_SERVER
          value: "false"
        {{- with .extraEnv }}
        {{- toYaml . | nindent 8 }}
        {{- end }}
      envFrom:
        - secretRef: {name: {{ .root.Values.apiKeysSecret }}}    # the same keys the API was started with
      resources:
        {{- toYaml .resources | nindent 8 }}
      {{- with .volumeMounts }}
      volumeMounts:
        {{- toYaml . | nindent 8 }}
      {{- end }}
  {{- with .volumes }}
  volumes:
    {{- toYaml . | nindent 4 }}
  {{- end }}
{{- end }}
