# Validate a Jenkinsfile

The Jenkins Declarative Pipeline linter checks a complete Jenkinsfile for syntax and pipeline structure before it runs. It does not start a build, deploy an application or prove that the pipeline's commands work. Use it on the local file before committing changes.

## 1. Connect to Jenkins

The Jenkins controller is private. Use an AWS profile that can start a Systems Manager session and obtain the Jenkins EC2 instance ID from the AWS console or the project's Terraform output. Replace the example values below with your own, then start the port-forwarding session:

```powershell
$loreonAwsProfile = "your-aws-profile"
$loreonJenkinsInstance = "your-jenkins-instance-id"

aws sso login --profile $loreonAwsProfile
aws ssm start-session `
  --target $loreonJenkinsInstance `
  --document-name AWS-StartPortForwardingSession `
  --parameters "portNumber=8080,localPortNumber=18085" `
  --region eu-west-1 `
  --profile $loreonAwsProfile
```

On Linux with Bash, use the same profile and instance ID:

```bash
loreon_aws_profile="your-aws-profile"
loreon_jenkins_instance="your-jenkins-instance-id"

aws sso login --profile "$loreon_aws_profile"
aws ssm start-session \
  --target "$loreon_jenkins_instance" \
  --document-name AWS-StartPortForwardingSession \
  --parameters "portNumber=8080,localPortNumber=18085" \
  --region eu-west-1 \
  --profile "$loreon_aws_profile"
```

Use your organization's AWS sign-in method if it does not use SSO. Keep this terminal open, and confirm Jenkins opens at [http://127.0.0.1:18085](http://127.0.0.1:18085). If a tunnel is already running on that port, reuse it.

## 2. Prepare Jenkins authentication

Sign in to Jenkins with an account allowed to use the linter. If you do not have an API token, open your Jenkins user menu, select **Configure → API Token → Add new Token**, give it a name and select **Generate**. Copy the token when Jenkins displays it; Jenkins does not show it again. Do not put the token in the Jenkinsfile or share it in screenshots.

## 3. Validate the local file

Open another PowerShell terminal at the repository root. The example checks the [UI Jenkinsfile](../src/ui/Jenkinsfile); change `$loreonJenkinsfile` to the file you want to check. Enter your Jenkins username and **API token**, rather than your password, when prompted.

```powershell
$loreonJenkinsfile = "src/ui/Jenkinsfile"
if (-not (Test-Path -LiteralPath $loreonJenkinsfile)) {
    throw "Jenkinsfile not found. Run this from the repository root."
}

Add-Type -AssemblyName System.Net.Http
$loreonCredential = Get-Credential -Message "Enter your Jenkins username and API token"
if (-not $loreonCredential) { throw "Jenkins authentication was cancelled." }

$loreonClient = [System.Net.Http.HttpClient]::new()
$loreonForm = [System.Net.Http.MultipartFormDataContent]::new()
try {
    $loreonUserToken = "{0}:{1}" -f $loreonCredential.UserName, $loreonCredential.GetNetworkCredential().Password
    $loreonAuth = [Convert]::ToBase64String([System.Text.Encoding]::UTF8.GetBytes($loreonUserToken))
    $loreonClient.DefaultRequestHeaders.Authorization =
        [System.Net.Http.Headers.AuthenticationHeaderValue]::new("Basic", $loreonAuth)

    $loreonSource = Get-Content -LiteralPath $loreonJenkinsfile -Raw -Encoding UTF8
    $loreonForm.Add([System.Net.Http.StringContent]::new($loreonSource, [System.Text.Encoding]::UTF8), "jenkinsfile")
    $loreonResponse = $loreonClient.PostAsync(
        "http://127.0.0.1:18085/pipeline-model-converter/validate", $loreonForm
    ).GetAwaiter().GetResult()
    try {
        $loreonResult = $loreonResponse.Content.ReadAsStringAsync().GetAwaiter().GetResult()
        if (-not $loreonResponse.IsSuccessStatusCode) {
            throw "Jenkins returned HTTP $([int]$loreonResponse.StatusCode): $loreonResult"
        }
        Write-Output $loreonResult
    } finally {
        $loreonResponse.Dispose()
    }
} finally {
    $loreonForm.Dispose()
    $loreonClient.Dispose()
    Remove-Variable loreonCredential, loreonUserToken, loreonAuth -ErrorAction SilentlyContinue
}
```

The expected response is **Jenkinsfile successfully validated**. A response containing **Errors encountered validating Jenkinsfile** identifies issues to fix; correct the local file and repeat the check. An HTTP success response alone does not mean the Jenkinsfile is valid.

On Linux with Bash, open another terminal at the repository root and run the following. Enter your API token when `curl` prompts for a password; it prompts once per file.

```bash
read -r -p 'Jenkins username: ' loreon_jenkins_user
for loreon_jenkinsfile in src/ui/Jenkinsfile src/catalog/Jenkinsfile src/cart/Jenkinsfile src/checkout/Jenkinsfile src/orders/Jenkinsfile; do
  printf '\n--- %s ---\n' "$loreon_jenkinsfile"
  curl -fsS --user "$loreon_jenkins_user" \
    --form "jenkinsfile=<$loreon_jenkinsfile" \
    http://127.0.0.1:18085/pipeline-model-converter/validate || break
  printf '\n'
done
unset loreon_jenkins_user loreon_jenkinsfile
```

Check each response for **Jenkinsfile successfully validated**, and repeat the check after changing a Jenkinsfile.

Repeat the check for the files relevant to the change:

| Application | Local file |
| --- | --- |
| UI | [`src/ui/Jenkinsfile`](../src/ui/Jenkinsfile) |
| Catalog | [`src/catalog/Jenkinsfile`](../src/catalog/Jenkinsfile) |
| Carts | [`src/cart/Jenkinsfile`](../src/cart/Jenkinsfile) |
| Checkout | [`src/checkout/Jenkinsfile`](../src/checkout/Jenkinsfile) |
| Orders | [`src/orders/Jenkinsfile`](../src/orders/Jenkinsfile) |

If the connection fails, check the tunnel and Jenkins address. For an authentication or authorization error, check the Jenkins username, API token and account permissions. When finished, stop the tunnel with **Ctrl+C**. Revoke the API token from the Jenkins user configuration if it is no longer needed.
