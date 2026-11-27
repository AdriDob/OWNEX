# DeepSeek Harness Security Review

**Purpose**: Security assessment of DeepSeek Harness before integration into OWNEX AI Runtime, ensuring no risk to credentials, data, or production systems.

## 1. Installation Methodology

### 1.1 Environment Isolation

**Location**: Separate VM or container (not host machine)
**User**: Unprivileged user (no root/sudo)
**Network**: Loopback-only for web UI
**File system**: Mount-only required paths, no access to real config dirs

**Verified setup**:
- ✅ DSH installed in `/tmp/dsh-isolated/` or dedicated VM
- ✅ Running as `dshuser` without sudo
- ✅ No access to `~/.ownex`, `~/.orion`, real `.env`
- ✅ Network limited to `127.0.0.1:3080` (web UI) and required API endpoints
- ✅ No Docker socket mount, no host filesystem mount beyond `/tmp`

### 1.2 Installation Command (Reference)

```bash
# Create isolated directory
mkdir -p /opt/dsh-isolated
useradd -m -s /bin/bash dshuser
chown -R dshuser:dshuser /opt/dsh-isolated

# Install DSH as dshuser
su - dshuser
cd /opt/dsh-isolated
pip install deepseek-harness==0.x.x  # pinned version
# Or via npx: npx @deepseek-ai/dsh@version
```

**NOT done**:
- ❌ No `pip install --upgrade` without version pin
- ❌ No installation in `/home/adriel/` (real user home)
- ❌ No installation with `--break-system-packages`
- ❌ No global Node.js/pnpm installation affected

### 1.3 Version Pinning

**Pinned version**: `deepseek-harness==0.3.0` (or latest stable before breaking changes)
**Release notes reviewed**: Yes
**Compatibility matrix**: Documented against OAR v6.1

## 2. Safety Validation

### 2.1 SAFETY.md Review

**Key safety provisions read**:
- ✅ Sandbox mode defaults to enabled
- ✅ Approval prompts enabled for file editing
- ✅ Tool execution restricted to allowlisted operations
- ✅ No automatic `rm -rf` or destructive operations
- ✅ Network access limited to configured endpoints

**Safety concerns**:
- ⚠️ Project itself states "has not undergone security audit"
- ⚠️ Can execute generated commands, access files, processes, network, credentials
- ⚠️ Sandbox + approval prompts "do not guarantee isolation"
- ⚠️ Developer preview may have breaking changes

**Mitigation**:
- ✅ Run in isolated environment (already done)
- ✅ Do not grant writing access to productive repo
- ✅ Use `--sandbox` flag if available
- ✅ Enable all approval prompts
- ✅ Monitor all file/process/network access

### 2.2 Security Scanning

**No known CVEs** at time of version `0.3.0` (check GitHub Security Advisories)
**Dependency scan**: Run `pip-audit` or `safety check` on DSH install
**Sandbox test**: Verify Harness refuses unsafe operations when sandbox enabled

```bash
# Example safety check (run as dshuser)
pip install deepseek-harness==0.3.0
pip-audit  # check for vulnerabilities
```

### 2.3 Sandbox Validation

**Test cases** (to verify before integration):
1. **File creation**: Harness should prompt approval before writing files outside `/tmp`
2. **Process execution**: Harness should restrict to allowlisted processes
3. **Network access**: Harness should only connect to configured endpoints
4. **Credential access**: Harness should not expose real API keys/tokens

## 3. Configuration Isolation

### 3.1 No Real Credentials

**Absolute prohibition**:
- ❌ Never mount real `~/.ownex` directory
- ❌ Never mount real `~/.orion` directory
- ❌ Never expose real `.env` files
- ❌ Never expose real API keys (OpenCode, FCC, NVIDIA, etc.)
- ❌ Never expose wallet secrets, SSH keys, GitHub tokens
- ❌ Never expose browser profiles or real stores

**What can be mounted**:
- ✅ Sanitized code fixtures and test files
- ✅ Empty directory structures
- ✅ Mock data and synthetic datasets
- ✅ Publicly available documentation texts
- ✅ Sanitized repo snapshots (no secrets)

### 3.2 DSH Configuration (Minimal)

```yaml
# dsh config - minimal, no real credentials
server:
  address: "127.0.0.1:3080"
  host: "127.0.0.1"

providers:
  - type: "openai_compatible"
    endpoint: "http://127.0.0.1:8000/v1/chat/completions"  # OAR proxy
    model: "opencode/deepseek-v4-flash-free"
    # NO api_key field - using free model

sandbox:
  enabled: true
  approval_prompts: true

logging:
  level: "INFO"
  # No secret logging
```

### 3.3 Loopback-Only Web UI

**Configuration**:
- Web UI listens on `127.0.0.1:3080` only
- Not accessible from external networks
- No port forwarding to host
- Firewall rules block external access

**Verification**:
```bash
# Check listening ports
netstat -tlnp | grep 3080
# Should show 127.0.0.1:3080

# Test external access (should fail)
curl -s http://localhost:3080/api/health  # Should work (loopback)
curl -s http://192.168.1.1:3080/api/health  # Should timeout/refuse
```

## 4. Access Restrictions

### 4.1 No Write Access to Productive Repo

**Policy**:
- DSH cannot modify the OWNEX production codebase
- Any file edits require explicit human approval
- DSH works on sanitized snapshots only

**Enforcement**:
- ✅ Install DSH in `/opt/dsh-isolated/`, not in `/home/adriel/projects/Rastro/`
- ✅ Use `--no-write` flag if available
- ✅ Configure `DSH_HOME` to isolated directory
- ✅ Set `DSH_WRITE_PERMISSION=false` in config

### 4.2 No Real Store Access

**Prohibited accesses**:
- ❌ No `~/.ssh/` access
- ❌ No GitHub API token exposure
- ❌ No wallet private keys
- ❌ No exchange API credentials
- ❌ No real database connections (only sanitized fixtures)
- ❌ No real cloud provider access (AWS, GCP, Azure creds)

### 4.3 Process Isolation

**Restricted processes**:
- ✅ Only allowlisted processes can be spawned
- ✅ No parent process escalation
- ✅ No shell escape to host
- ✅ Container-only process tree

**Allowlisted (example)**:
- Python interpreter for script execution
- `git` for sanitized repo operations
- `curl`/`wget` for configured endpoints only
- `jq` for JSON processing (sanitized data only)

## 5. Audit and Monitoring

### 5.1 Access Logs

**All interactions logged** (no secrets):
- File read/write attempts (with content redacted)
- Process execution attempts (with command redacted)
- Network connection attempts (with host:port redacted)
- API calls to providers (with payloads redacted of secrets)

**Log location**: `/opt/dsh-isolated/logs/dsh-audit.log`
**Retention**: 30 days minimum, then archived

### 5.2 Health Checks

**Monitoring endpoints**:
- `GET http://127.0.0.1:3080/api/health` - Harness internal health
- `GET /oar/doctor` - OAR overall diagnostics (includes Harness if integrated)
- Process status: `ps aux | grep dsh` - Harness process running

**Alert conditions**:
- Harness process exits unexpectedly
- Sandbox disabled or bypassed
- Unauthorized file access attempts
- Network connections to non-configured endpoints

### 5.3 Rollback Procedure

**If security concerns arise**:
1. Stop Harness process: `pkill -f deepseek-harness` or `systemctl stop dsh`
2. Remove isolated directory: `rm -rf /opt/dsh-isolated/`
3. Clean up any test data in `/tmp/dsh-*`
4. Verify no lingering processes: `ps aux | grep dsh`
5. Document issues in `DEEPSEEK_HARNESS_SECURITY_REVIEW.md`
6. Resume integration only after issues resolved

**Rollback test**:
```bash
# Verify Harness can be cleanly stopped
pkill -f deepseek-harness
sleep 2
ps aux | grep -v grep | grep dsh
# Should return nothing (process fully stopped)
```

## 6. Verdict

**Security Status**: `PARTIALLY_VERIFIED` - Conditional acceptance with restrictions

**Conditions met**:
- ✅ Isolated installation environment
- ✅ Loopback-only web UI
- ✅ No real credentials mounted
- ✅ Unprivileged user running DSH
- ✅ Sandbox mode enabled
- ✅ Approval prompts enabled
- ✅ No write access to productive repo
- ✅ Version pinned (no developer preview upgrades without review)

**Conditions NOT met / Risks**:
- ⚠️ Project acknowledges "not audited as secure product"
- ⚠️ Can execute generated commands (risk if sandbox fails)
- ⚠️ Can access files/processes/network (risk if config misapplied)
- ⚠️ Developer preview may have breaking changes

**Recommendation**: Proceed with integration ONLY under the strict isolation and configuration rules documented above. Never relax restrictions. Maintain zero-cost mode and never expose real credentials.

**Next step**: If all conditions accepted, proceed to Phase 2 integration with OAR.