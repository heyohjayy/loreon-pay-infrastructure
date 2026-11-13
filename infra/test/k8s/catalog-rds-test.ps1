<#
.SYNOPSIS
    Configure and test the development catalog's RDS database login.

.DESCRIPTION
    This script prepares the login used by the catalog service, not a login
    for a person. It then connects as that service login and runs one
    temporary read/write test against catalogdb over verified TLS.

    Before running it, the catalog-rds-client pod must be ready in dev and
    the AWS RDS certificate bundle must be at /tmp/rds-ca.pem in that pod.
    The selected AWS profile needs access to the cluster and both secrets.

    The script can create or change the dev catalog_user database account.
    After a successful test, it may update the current catalog application
    secret. A failed test can leave the database account changed; correct the
    failure before deploying the application.

    Credentials are not intentionally printed. Temporary credential files
    are used in the client pod and, when updating the application secret, in
    the Windows user temp directory. Normal cleanup removes those files.

.PARAMETER AwsProfile
    AWS CLI profile used to reach the project's AWS account.
.PARAMETER AwsRegion
    Region containing the EKS cluster, RDS database, and secrets.
.PARAMETER ClusterName
    Project cluster name used to find the dev database and its secret.
#>
param(
    [string] $AwsProfile = 'loreon-pay',
    [string] $AwsRegion = 'eu-west-1',
    [string] $ClusterName = 'loreon-pay'
)

$ErrorActionPreference = 'Stop'
$databaseId = "$ClusterName-dev-catalog"
$applicationSecretId = "$ClusterName/dev/catalog-db"

# These helpers capture AWS CLI output for the script and stop if a request fails.
function Invoke-AwsText([string[]] $CliArgs) {
    $result = & aws @CliArgs --region $AwsRegion --profile $AwsProfile --output text
    if ($LASTEXITCODE -ne 0) { throw 'An AWS request failed. Stop here.' }
    return ($result -join "`n").Trim()
}

function Invoke-AwsJson([string[]] $CliArgs) {
    $result = & aws @CliArgs --region $AwsRegion --profile $AwsProfile --output json
    if ($LASTEXITCODE -ne 0) { throw 'An AWS request failed. Stop here.' }
    return (($result -join "`n") | ConvertFrom-Json)
}

# Base64 keeps the input well formed when sent to the pod; it is not encryption.
function Encode-Text([string] $Value) {
    return [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($Value))
}

# MariaDB reads credentials from this temporary option file instead of command arguments.
# The CA bundle and hostname verification ensure the connection reaches the intended RDS server.
function New-ClientConfig([string] $User, [string] $Password, [string] $DbHost) {
    $escapedPassword = $Password.Replace('\', '\\').Replace('"', '\"')
    return @"
[client]
host=$DbHost
user=$User
password="$escapedPassword"
protocol=tcp
ssl-ca=/tmp/rds-ca.pem
ssl-verify-server-cert
"@
}

# Verify that kubectl targets the same cluster as the selected AWS profile
# before sending any database credentials to the client pod.
$expectedContext = Invoke-AwsText -CliArgs @('eks', 'describe-cluster', '--name', $ClusterName, '--query', 'cluster.arn')
$currentContext = & kubectl config current-context
if ($LASTEXITCODE -ne 0 -or $currentContext -ne $expectedContext) {
    throw 'The Kubernetes context does not match the AWS cluster. Stop here.'
}

# Find the dev database endpoint and the ARN of its RDS-managed administrator secret.
$rds = Invoke-AwsJson -CliArgs @(
    'rds', 'describe-db-instances', '--db-instance-identifier', $databaseId,
    '--query', 'DBInstances[0].{Host:Endpoint.Address,MasterSecret:MasterUserSecret.SecretArn}'
)
if (-not $rds.Host -or $rds.Host -notmatch '^[a-z0-9.-]+\.rds\.amazonaws\.com$' -or -not $rds.MasterSecret) {
    throw 'The RDS endpoint or its managed administrator secret is unavailable. Stop here.'
}

# The administrator login is used only to configure the application account.
# Capture its credentials in memory without printing the secret value.
$masterText = Invoke-AwsText -CliArgs @('secretsmanager', 'get-secret-value', '--secret-id', $rds.MasterSecret, '--query', 'SecretString')
$master = $masterText | ConvertFrom-Json
if (-not $master.username -or $master.username -notmatch '^[A-Za-z][A-Za-z0-9_]*$' -or -not $master.password) {
    throw 'The RDS-managed administrator credentials are incomplete. Stop here.'
}

# Reuse a previously created application password; generate one on a fresh build.
# Existing passwords must use this guide's 64-character hexadecimal format.
# If the current secret has old fields, replace its current value after the test
# with just the application username and password; older versions may remain.
$secretInfo = Invoke-AwsJson -CliArgs @('secretsmanager', 'describe-secret', '--secret-id', $applicationSecretId)
$hasCurrentVersion = $false
if ($secretInfo.VersionIdsToStages) {
    foreach ($version in $secretInfo.VersionIdsToStages.PSObject.Properties) {
        if (@($version.Value) -contains 'AWSCURRENT') { $hasCurrentVersion = $true; break }
    }
}

$writeApplicationSecret = $true
if ($hasCurrentVersion) {
    $appText = Invoke-AwsText -CliArgs @('secretsmanager', 'get-secret-value', '--secret-id', $applicationSecretId, '--query', 'SecretString')
    $appSecret = $appText | ConvertFrom-Json
    $appPassword = $appSecret.password
    if ($appPassword -notmatch '^[0-9a-fA-F]{64}$') {
        throw 'The existing catalog password has an unexpected format. Stop here without changing it.'
    }
    $secretKeys = @($appSecret.PSObject.Properties.Name)
    $writeApplicationSecret = $appSecret.username -ne 'catalog_user' -or $secretKeys.Count -ne 2
} else {
    $randomBytes = New-Object byte[] 32
    $random = [Security.Cryptography.RandomNumberGenerator]::Create()
    try { $random.GetBytes($randomBytes) } finally { $random.Dispose() }
    $appPassword = [BitConverter]::ToString($randomBytes).Replace('-', '').ToLowerInvariant()
}

# Prepare separate connection settings for the administrator and application.
# The SQL creates or updates the service login and grants catalogdb permissions
# needed for the application and its test. '%' permits any network-reachable
# source to attempt authentication; the RDS security group limits network access.
$adminConfig = New-ClientConfig -User $master.username -Password $master.password -DbHost $rds.Host
$appConfig = New-ClientConfig -User 'catalog_user' -Password $appPassword -DbHost $rds.Host
$setupSql = @"
CREATE USER IF NOT EXISTS 'catalog_user'@'%' IDENTIFIED BY '$appPassword' REQUIRE SSL;
ALTER USER 'catalog_user'@'%' IDENTIFIED BY '$appPassword' REQUIRE SSL;
GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, ALTER, INDEX, REFERENCES, CREATE TEMPORARY TABLES ON catalogdb.* TO 'catalog_user'@'%';
"@

# Send credentials over standard input, never in a command argument or pod manifest.
# The shell creates private files, configures the login, and then connects as that
# login to insert and read a temporary row. The table disappears with the session.
# TLS certificate and hostname verification are enabled for both connections.
# The private files in the client container are removed when the shell exits.
$remote = @'
set -eu
umask 077
workdir="$(mktemp -d /tmp/loreon-rds-XXXXXX)"
trap 'rm -rf "$workdir"' EXIT
printf '%s' '__ADMIN_CONFIG__' | base64 -d > "$workdir/admin.cnf"
printf '%s' '__APP_CONFIG__' | base64 -d > "$workdir/app.cnf"
printf '%s' '__SETUP_SQL__' | base64 -d > "$workdir/setup.sql"

show_error_code() {
  sed -n 's/^\(ERROR [0-9][0-9]* ([A-Z0-9][A-Z0-9]*)\).*/\1/p' "$1" >&2
}

if ! mariadb --defaults-file="$workdir/admin.cnf" < "$workdir/setup.sql" > "$workdir/setup.out" 2> "$workdir/setup.err"; then
  show_error_code "$workdir/setup.err"
  echo 'Catalog login setup failed.' >&2
  exit 1
fi

if ! mariadb --defaults-file="$workdir/app.cnf" --database=catalogdb --batch --skip-column-names > "$workdir/test.out" 2> "$workdir/test.err" <<'SQL'
CREATE TEMPORARY TABLE loreon_catalog_test (message VARCHAR(30));
INSERT INTO loreon_catalog_test VALUES ('CATALOG_RDS_TEST_OK');
SELECT message FROM loreon_catalog_test;
SQL
then
  show_error_code "$workdir/test.err"
  echo 'Catalog read/write test failed.' >&2
  exit 1
fi

grep -qx 'CATALOG_RDS_TEST_OK' "$workdir/test.out"
echo 'CATALOG_RDS_TEST_OK'
'@
$remote = $remote.Replace('__ADMIN_CONFIG__', (Encode-Text $adminConfig))
$remote = $remote.Replace('__APP_CONFIG__', (Encode-Text $appConfig))
$remote = $remote.Replace('__SETUP_SQL__', (Encode-Text $setupSql))

# A failure here may occur after the database account has already been changed.
# Do not report success or update the application secret unless the test passes.
$testOutput = $remote | & kubectl exec -i -n dev catalog-rds-client -c client -- sh -c "tr -d '\r' | sh"
if ($LASTEXITCODE -ne 0 -or @($testOutput) -notcontains 'CATALOG_RDS_TEST_OK') {
    throw 'The catalog setup or test failed. The application secret was not updated.'
}

# Store the tested application credentials only when the secret is new or needs
# updating. The existing RDS-managed administrator secret is not overwritten.
if ($writeApplicationSecret) {
    # AWS CLI reads a temporary file in the user's temp directory; delete it after the request.
    $tempSecret = Join-Path $env:TEMP ("loreon-catalog-" + [Guid]::NewGuid().ToString('N') + '.json')
    try {
        $stream = [IO.File]::Open($tempSecret, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::None)
        try {
            $value = @{ username = 'catalog_user'; password = $appPassword } | ConvertTo-Json -Compress
            $bytes = [Text.Encoding]::UTF8.GetBytes($value)
            $stream.Write($bytes, 0, $bytes.Length)
        } finally {
            $stream.Dispose()
        }
        $null = Invoke-AwsText -CliArgs @('secretsmanager', 'put-secret-value', '--secret-id', $applicationSecretId, '--secret-string', "file://$tempSecret", '--query', 'VersionId')
    } catch {
        throw 'The database login was configured, but the application secret could not be updated. Fix the reported AWS error and run the script again.'
    } finally {
        if (Test-Path -LiteralPath $tempSecret) {
            Remove-Item -LiteralPath $tempSecret -Force -ErrorAction Stop
        }
    }
}

# Success means the database login, read/write test, and required secret update passed.
Write-Output 'CATALOG_RDS_TEST_OK'
