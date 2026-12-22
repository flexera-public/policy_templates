#!/usr/bin/env python3
"""
Extract REST API calls from Flexera Policy Templates.

This script parses Flexera policy template (.pt) files and extracts information about
all REST API calls, including the HTTP method, endpoint URL, target service (AWS, Azure,
GCP, Oracle, Flexera, etc.), and fields extracted from the response.

Usage:
    python policy_api_list_generator.py [--output-dir DIR]

    --output-dir DIR  Write output files to DIR instead of the default
                      data/policy_api_list/ directory. Useful for writing to
                      a temporary location (e.g. /tmp) in CI pipelines.

The script will process all policies listed in data/active_policy_list/active_policy_list.json
and output results to:
    - <output-dir>/policy_api_list.json
    - <output-dir>/policy_api_list.csv
"""

import sys
import re
import csv
import json
import argparse
import urllib.parse
import urllib.request
from pathlib import Path


# Canonical ordered list of fields written to the CSV output.
# Any new field added to api_call records must also be added here.
CSV_OUTPUT_FIELDS = [
    'policy_name', 'policy_file', 'policy_version', 'datasource_name',
    'api_service', 'method', 'endpoint', 'operation', 'field', 'permission',
]

# Directory containing this script — used to locate the data/ subdirectory
_TOOL_DIR = Path(__file__).parent


def _load_data_file(filename):
    """Load a JSON data file from this script's data/ subdirectory.

    Raises FileNotFoundError / json.JSONDecodeError on failure so that missing
    or malformed data files produce an immediate, clear error rather than silent
    wrong output.
    """
    with open(_TOOL_DIR / 'data' / filename) as f:
        return json.load(f)


# Flexera IAM role definitions (name -> list of permissions), shared with the rest of the repo
_FLEXERA_IAM_ROLES_FILE = _TOOL_DIR.parent.parent / 'data' / 'flexera' / 'iam_roles.json'


# Public Flexera One OpenAPI spec. Where it lists the permissions an operation requires, it is
# treated as the source of truth for Flexera API calls (data/flexera_api_permissions.json is the
# fallback for operations the spec does not cover or does not annotate).
OPENAPI_SPEC_URL = 'https://raw.githubusercontent.com/flexera-public/unified-openapi/refs/heads/main/openapi3.json'

_OPENAPI_SCOPES_RE = re.compile(r'\*\*Required security scopes for [^*]+\*\*:\n((?:[ \t]*\* .*(?:\n|$))+)')
_OPENAPI_METHODS = ('get', 'post', 'put', 'patch', 'delete')


def load_flexera_openapi_operations(source, timeout=60):
    """Load the Flexera OpenAPI spec (a URL or local file path) into a list of operations.

    Each operation is {'method', 'path', 'regex', 'placeholders', 'permissions'}. `permissions` holds
    the IAM permissions in the operation's "Required security scopes" description (all of them are
    required; the generic `common:*` scopes are ignored) and is empty when the spec does not say.
    Operations are sorted so that paths with fewer {placeholders} are matched first, which keeps
    `/costs/export` from being swallowed by `/costs/{id}`.
    """
    if re.match(r'https?://', source):
        with urllib.request.urlopen(source, timeout=timeout) as response:
            spec = json.load(response)
    else:
        with open(source) as f:
            spec = json.load(f)

    operations = []
    for path, path_item in spec.get('paths', {}).items():
        regex = re.compile('^' + re.sub(r'\\\{[^}]+\\\}', '[^/]+', re.escape(path.rstrip('/'))) + '/?$')
        for method, operation in path_item.items():
            if method not in _OPENAPI_METHODS:
                continue
            scopes = _OPENAPI_SCOPES_RE.search(operation.get('description') or '')
            permissions = []
            if scopes:
                first_scope = scopes.group(1).strip().split('\n')[0]
                for scope in re.sub(r'^\s*\*\s*|`', '', first_scope).split('+'):
                    if scope.strip() and not scope.startswith('common:'):
                        permissions.append(scope.strip())
            operations.append({
                'method': method.upper(),
                'path': path,
                'regex': regex,
                'placeholders': path.count('{'),
                'permissions': sorted(set(permissions)),
            })
    operations.sort(key=lambda op: op['placeholders'])
    return operations


def _load_flexera_iam_roles():
    """Return {role name: set of permissions} from data/flexera/iam_roles.json."""
    with open(_FLEXERA_IAM_ROLES_FILE) as f:
        return {r['name']: set(r.get('permissions', [])) for r in json.load(f)}


def _least_privileged_roles(required, roles):
    """Return the role, or comma-separated pair of roles, granting `required` with the fewest permissions.

    Candidates are compared by the number of distinct permissions they grant in total, then by
    role count, then by name. Returns None if no single role or pair of roles covers `required`.
    """
    # Only roles that hold at least one required permission can contribute to a solution.
    relevant = {name: perms for name, perms in roles.items() if perms & required}
    best = None
    names = sorted(relevant)
    for i, a in enumerate(names):
        if required <= relevant[a]:
            key = (len(relevant[a]), 1, a)
            best = min(best, key) if best else key
        for b in names[i + 1:]:
            if required <= relevant[a] | relevant[b]:
                key = (len(relevant[a] | relevant[b]), 2, f"{a}, {b}")
                best = min(best, key) if best else key
    return best[2] if best else None


def _load_flexera_api_role_rules():
    """Compile data/flexera_api_permissions.json into rules that resolve to a Flexera IAM role.

    Each rule's required permissions are resolved against data/flexera/iam_roles.json to the
    role (or, when no single role holds all of them, the pair of roles) that grants the fewest
    distinct permissions overall, unless the rule pins a role. A pair is reported as a
    comma-separated, alphabetically sorted string such as "billing_center_admin, iam_admin".
    A rule with a truthy `spec_override` keeps its own permissions even where the OpenAPI spec
    lists different ones; the value should explain why.
    Raises ValueError if a rule references an unknown permission or a pinned role that does not
    hold the required permissions, so stale data fails loudly instead of producing wrong output.
    """
    roles = _load_flexera_iam_roles()

    compiled = []
    for rule in _load_data_file('flexera_api_permissions.json')['rules']:
        required = set(rule['permissions'])
        pinned = rule.get('role')
        if not required:
            # Calls that need no Flexera IAM role (unauthenticated, no-op, or a non-IAM
            # role such as the FlexNet Manager "Web Service" role named by the rule).
            role = pinned
        elif pinned:
            if pinned not in roles or not required <= roles[pinned]:
                raise ValueError(f"Role '{pinned}' does not grant {sorted(required)} (rule path {rule['path']})")
            role = pinned
        else:
            role = _least_privileged_roles(required, roles)
            if not role:
                raise ValueError(f"No Flexera role or pair of roles grants {sorted(required)} (rule path {rule['path']})")
        methods = rule['method']
        methods = [methods] if isinstance(methods, str) else methods
        compiled.append((set(m.upper() for m in methods), re.compile(rule['path']), role, sorted(required), bool(rule.get('spec_override'))))
    return compiled


class PolicyTemplateParser:
    """Parser for Flexera Policy Template files."""

    # Loaded from data/service_patterns.json
    SERVICE_PATTERNS = _load_data_file('service_patterns.json')

    # Maps common CWF host variable expressions to resolved host values
    CWF_HOST_MAP = {
        'rs_optima_host': 'rs_optima_host',
        '$rs_optima_host': 'rs_optima_host',
        '$$rs_optima_host': 'rs_optima_host',
        'optima_host': 'rs_optima_host',
        'rs_governance_host': 'rs_governance_host',
        '$governance_host': 'rs_governance_host',
        '$$governance_host': 'rs_governance_host',
        'governance_host': 'rs_governance_host',
        '$param_azure_endpoint': 'management.azure.com',
        'param_azure_endpoint': 'management.azure.com',
        '$$flexera_api_host': 'flexera_api_host',
        'flexera_api_host': 'flexera_api_host',
        '$flexera_api_host': 'flexera_api_host',
        'api_host': 'flexera_api_host',
        'turbonomic_endpoint': 'turbonomic_host',
        'param_turbonomic_host': 'turbonomic_host',
        '$param_turbonomic_host': 'turbonomic_host',
    }

    # ===== CLASS-LEVEL CONSTANTS =====
    # All inline constants have been hoisted here so they are defined in exactly
    # one place and referenced via self.CONSTANT_NAME inside each method.

    # ----- AWS constants -----

    # All three AWS constants loaded from data/aws_service_map.json
    _aws_service_map = _load_data_file('aws_service_map.json')
    AWS_HOST_TO_SERVICE = _aws_service_map['host_to_service']
    AWS_VERSION_TO_SERVICE = _aws_service_map['version_to_service']
    AWS_QUERY_ACTION_SERVICES = set(_aws_service_map['query_action_services'])

    # Query-string keys that uniquely identify S3 bucket/object sub-operations.
    # Presence of any of these keys in the URL query string means this is an S3 call,
    # even when the host could not be resolved to an S3 hostname.
    S3_OPERATION_QUERY_KEYS = {
        "acl", "logging", "encryption", "uploadId", "uploads",
        "tagging", "versioning", "publicAccessBlock", "intelligent-tiering",
        "lifecycle", "policy", "location",
    }

    # ----- Azure ARM constants -----

    # Maps a val() field name extracted from a datasource path directive to a
    # synthetic ARM path.  Used when the path is entirely dynamic
    # (e.g. path val(iter_item, "vmId")).
    FIELD_TO_ARM_PATH = {
        "vmId": "/subscriptions/{id}/resourceGroups/{rg}/providers/"
                "Microsoft.Compute/virtualMachines/{name}",
    }

    # Maps a parameter name suffix to a synthetic placeholder host.
    # Used when a datasource uses `host $param_xxx` and the parameter has
    # no default value, but the parameter name alone reveals which service
    # is being called.  The auth credential is checked as an additional
    # signal where possible.
    PARAM_NAME_TO_HOST = {
        # CBI ingestion: user provides their own S3 bucket hostname
        "s3_hostname":   "{bucket}.s3.amazonaws.com",
        # CBI ingestion: user provides their own Azure blob hostname
        "blob_hostname": "{account}.blob.core.windows.net",
        # Kubecost: user provides their own Kubecost server hostname
        "kubecost_host": "{kubecost_host}",
    }

    # Loaded from data/azure_sub_resource_permissions.json
    SUB_RESOURCE_MAP = _load_data_file('azure_sub_resource_permissions.json')

    # Maps CWF action suffixes (e.g. "/start") to the ARM resource type they target.
    # Used in _resolve_azure_cwf_href when the escalation context is missing or invalid.
    ACTION_TO_ARM_TYPE = {
        "/start":      "Microsoft.Compute/virtualMachines",
        "/deallocate": "Microsoft.Compute/virtualMachines",
        "/powerOff":   "Microsoft.Compute/virtualMachines",
        "/restart":    "Microsoft.Compute/virtualMachines",
        "/redeploy":   "Microsoft.Compute/virtualMachines",
    }

    # Maps CWF href variable name hints to the ARM resource type they most likely represent.
    # Used as a secondary fallback in _resolve_azure_cwf_href after ACTION_TO_ARM_TYPE.
    VAR_HINT_TO_ARM_TYPE = {
        "instance":         "Microsoft.Compute/virtualMachines",
        "vm":               "Microsoft.Compute/virtualMachines",
        "virtual_machine":  "Microsoft.Compute/virtualMachines",
    }

    # ----- Flexera constants -----

    # Hosts of the Flexera platform APIs that data/flexera_api_permissions.json covers
    FLEXERA_API_HOSTS = ('{flexera_api_host}', '{rs_optima_host}', '{rs_governance_host}')

    # Other Flexera-operated hosts covered by the rules: the FlexNet Manager SOAP API and the
    # currency conversion API
    FLEXERA_OTHER_HOSTS_RE = re.compile(r'^(?:api\.app|slo(?:-uat)?\.app\.flexera|api\.xe-auth\.flexeraeng)')

    # Compiled from data/flexera_api_permissions.json and data/flexera/iam_roles.json
    FLEXERA_ROLE_RULES = _load_flexera_api_role_rules()
    FLEXERA_IAM_ROLES = _load_flexera_iam_roles()
    # Set by main() via load_flexera_openapi_operations(); empty means "rules file only"
    FLEXERA_OPENAPI_OPS = []
    # Calls where the OpenAPI spec and the rules file disagree on required permissions
    FLEXERA_OPENAPI_CONFLICTS = set()
    # Calls where a `spec_override` rule deliberately differs from the OpenAPI spec
    FLEXERA_OPENAPI_OVERRIDES = set()

    # ----- GCP constants -----

    # Loaded from data/gcp_service_map.json
    GCP_HOST_SERVICE = _load_data_file('gcp_service_map.json')

    # Loaded from data/gcp_recommender_permissions.json
    RECOMMENDER_TYPE_TO_PERMISSION = _load_data_file('gcp_recommender_permissions.json')

    # Loaded from data/gcp_cwf_permissions.json — nested dict: resource → method → action → permission
    GCP_COMPUTE_CWF_PERMISSIONS = _load_data_file('gcp_cwf_permissions.json')

    # Map: source GCP permission -> companion permissions implicitly required alongside it.
    # Some GCP operations always require a second permission on a different resource type.
    # The canonical example is disk snapshot creation needing compute.snapshots.create.
    IMPLICIT_PAIRS = {
        "compute.disks.createSnapshot": ["compute.snapshots.create"],
    }

    # ----- Operation name extraction constants -----

    # Maps short resource abbreviations to human-readable names, keyed by api_service.
    # Used in _extract_operation_name to expand terse URL path segments.
    RESOURCE_MAPPINGS = {
        "GCP": {
            "b": "Buckets",
            "o": "Objects",
            "iam": "IAM Policies",
        },
        "AWS": {
            "acls": "ACLs",
            "cors": "CORS",
            "encryption": "Encryption Configuration",
            "lifecycle": "Lifecycle Configuration",
            "logging": "Logging Configuration",
            "tagging": "Tags",
            "versioning": "Versioning Configuration",
            "location": "Location",
            "policy": "Policy",
        },
        "Oracle": {
            "o": "Object",
            "b": "Bucket",
        }
    }

    # URL path segment names that are runtime placeholders, not resource type names.
    # These are filtered out when deriving a human-readable operation name from the path.
    SKIP_PLACEHOLDERS = {
        "name", "id", "type", "value", "key", "username", "account",
        "project", "subscription", "resource", "region", "zone"
    }

    # Maps the prefix of an X-Amz-Target header value to its IAM service prefix.
    # Used in _aws_permission when the host is unresolvable but a target header is present
    # (e.g. the AWS Pricing API, whose host comes from a runtime parameter).
    AWS_TARGET_HEADER_SERVICE_MAP = {
        "AWSPriceListService": "pricing",
    }

    # CWF HTTP helper function names mapped to their HTTP method.
    # http_request uses an explicit verb: field instead.
    CWF_FUNC_TO_METHOD = {
        "http_get":    "GET",
        "http_post":   "POST",
        "http_patch":  "PATCH",
        "http_put":    "PUT",
        "http_delete": "DELETE",
    }

    # Variable names so generic they cannot reliably identify a GCP resource type.
    # _gcp_cwf_permission skips the generic fallback path for these names.
    GCP_GENERIC_VAR_NAMES = {"resource", "item", "data", "object", "result", "response"}

    # GCP Compute Engine resources scoped to the global namespace (not zonal/regional).
    # Used when building synthetic selfLink endpoint URLs in CWF define blocks.
    GCP_GLOBAL_CWF_RESOURCES = {
        "snapshot", "image", "firewall", "route", "network",
        "instanceTemplate", "httpHealthCheck", "httpsHealthCheck",
        "targetHttpProxy", "targetHttpsProxy", "backendService", "urlMap",
    }

    # GCP Compute Engine resources scoped to a region (not zone-specific).
    GCP_REGIONAL_CWF_RESOURCES = {
        "address", "subnetwork", "forwardingRule",
    }

    # Common English words that end in 's' but are NOT plurals.
    # Used by _format_operation_from_method to avoid spurious "List X" operation names.
    NON_PLURAL_WORDS = {
        "access", "address", "alias", "analysis", "basis", "bonus", "canvas",
        "class", "compress", "crisis", "express", "focus", "gas", "glass",
        "grass", "minus", "nexus", "process", "radius", "series", "status",
        "stress", "success", "synthesis", "terminus", "virus",
    }

    # Maps variable name prefixes to Azure ARM resource types.
    # Used in _resolve_azure_cwf_href when href is a parameter with no body assignment
    # and the variable name itself hints at the resource type (e.g. $snapshotId → snapshots).
    AZURE_VAR_NAME_TO_ARM = {
        "snapshot": "Microsoft.Compute/snapshots",
    }

    # Maps field name substrings to Azure ARM resource types.
    # Used in _resolve_azure_cwf_href when the RHS of an href assignment accesses a field
    # whose name hints at a resource type (e.g. $item['attached_vm'] → virtualMachines).
    AZURE_FIELD_TYPE_MAP = {
        "vm":           "virtualMachines",
        "virtual_machine": "virtualMachines",
        "attached_vm":  "virtualMachines",
    }

    # ===== INITIALISATION =====

    def __init__(self, file_path):
        """Initialise the parser for a single policy template file.

        The constructor reads the file contents immediately so that all
        subsequent method calls work on the in-memory string.

        Args:
            file_path: Path to the .pt policy template file (str or Path).
        """
        self.file_path = Path(file_path)
        self.content = self.file_path.read_text()
        self.policy_name = self._extract_policy_name()
        # Build a cache of parameter default/allowed_values at construction time to avoid
        # repeated full-file regex scans inside _resolve_parameter_from_content().
        self._param_cache = self._build_param_cache()
        # Memoization cache for _trace_datasource_api() to avoid redundant recursive scans.
        self._trace_cache = {}
        # Lazy-populated caches for expensive full-file scans.
        self._datasources_cache = None
        self._define_blocks_cache = None
        self.verbose = False

    def _extract_policy_name(self):
        """Extract the policy template name from the file."""
        match = re.search(r'^name\s+"([^"]+)"', self.content, re.MULTILINE)
        return match.group(1) if match else self.file_path.stem

    def _build_param_cache(self):
        """Build a {param_name: default_or_first_allowed_value} cache from all parameter blocks.

        Called once in __init__ so that _resolve_parameter_from_content() can do a
        single dict lookup instead of a full-file regex search for every call.
        """
        cache = {}
        for match in re.finditer(
            r'parameter\s+"([^"]+)"\s+do(.*?)^end\b',
            self.content, re.DOTALL | re.MULTILINE
        ):
            param_name = match.group(1)
            block_body = match.group(2)
            default_match = re.search(r'default\s+"([^"]+)"', block_body)
            if default_match:
                cache[param_name] = default_match.group(1)
            else:
                # Also capture unquoted numeric/boolean defaults
                unquoted_match = re.search(r'default\s+([\d.]+|true|false)\b', block_body)
                if unquoted_match:
                    cache[param_name] = unquoted_match.group(1)
                else:
                    allowed_match = re.search(r'allowed_values\s+"([^"]+)"', block_body)
                    if allowed_match:
                        cache[param_name] = allowed_match.group(1)
        return cache

    def _var_to_placeholder(self, var_name):
        """Map a variable name to a URL path placeholder string.

        This is the canonical implementation of the path-variable-to-placeholder
        mapping used when building endpoint URLs from template datasource paths.
        It covers the variable name patterns that appear in path join() or
        concatenation expressions.

        For host-variable resolution (which recognises additional names such as
        'account', 'bucket', 'zone'), call _get_semantic_placeholder instead.

        Args:
            var_name: Variable name from the template (e.g. 'region',
                      'billingCenter', 'bc_id', 'subscription').

        Returns:
            A curly-brace placeholder string such as '{region}', '{org}',
            '{billing_center}', or the generic fallback '{id}'.
        """
        var_lower = var_name.lower()

        # Match the same set of names that the original inline path-building code
        # recognised; order matches the original priority.
        if 'org' in var_lower:
            return '{org}'
        elif 'project' in var_lower:
            return '{project}'
        elif 'subscription' in var_lower:
            return '{subscription}'
        elif 'billing' in var_lower or var_lower.startswith('bc'):
            # Covers 'billing_center', 'billingCenter', 'bc_id', 'bc', etc.
            return '{billing_center}'
        elif 'region' in var_lower or 'homeregion' in var_lower:
            return '{region}'
        else:
            return '{id}'

    def _get_semantic_placeholder(self, var_name):
        """Map a variable name to a semantic placeholder for host-URL building.

        Extends _var_to_placeholder with additional host-oriented names
        (account, bucket, zone) that appear in host segments but not in path
        join() expressions.

        Args:
            var_name: Variable name (e.g., 'region', 'account_id', 'subscription')

        Returns:
            Semantic placeholder string (e.g., '{region}', '{account}', '{subscription}')
        """
        var_lower = var_name.lower()
        # Host-specific extras not covered by _var_to_placeholder
        if 'account' in var_lower:
            return '{account}'
        elif 'bucket' in var_lower:
            return '{bucket}'
        elif 'zone' in var_lower:
            return '{zone}'
        # Fall through to the shared path-variable logic
        return self._var_to_placeholder(var_name)

    # ===== PARSING HELPERS =====

    def _split_args_top_level(self, s):
        """Split a comma-separated argument string at top-level commas only.

        Parentheses are respected so that function calls like
        val($ds_flexera_api_hosts, "flexera") are not split in the middle.

        Args:
            s: Argument string (everything after the script/function name on the run_script line).

        Returns:
            List of argument strings with leading/trailing whitespace stripped.
        """
        parts = []
        current = ''
        depth = 0
        for ch in s:
            if ch in ('(', '[', '{'):
                depth += 1
                current += ch
            elif ch in (')', ']', '}'):
                depth -= 1
                current += ch
            elif ch == ',' and depth == 0:
                parts.append(current.strip())
                current = ''
            else:
                current += ch
        if current.strip():
            parts.append(current.strip())
        return parts

    def _resolve_run_script_arg(self, arg):
        """Resolve a single run_script argument expression to a host string.

        Handles the most common argument patterns seen in Flexera PT files:
        - Built-in host variables:    rs_optima_host, rs_governance_host
        - Flexera API host lookup:    val($ds_flexera_api_hosts, "flexera")
        - Template parameter:         $param_xxx (resolved via _resolve_parameter_from_content)

        Args:
            arg: A single argument string from a run_script call.

        Returns:
            Resolved host string, or None if not recognisable.
        """
        arg = arg.strip()

        # Bare built-in host variables
        if arg in ('rs_optima_host', 'rs_governance_host'):
            return arg

        # val($ds_flexera_api_hosts, "flexera") → flexera_api_host
        # (any key works — they all point to a Flexera endpoint host)
        if re.search(r'val\s*\(\s*\$ds_flexera_api_hosts\b', arg):
            return 'flexera_api_host'

        # $param_xxx → resolve via parameter default or allowed_values
        param_m = re.match(r'^\$param_(\w+)', arg)
        if param_m:
            param_name = 'param_' + param_m.group(1)
            resolved = self._resolve_parameter_from_content(param_name)
            if resolved:
                return resolved

        return None

    def _extract_host_from_param(self, host_pattern):
        """
        Extract actual host from parameter references.
        E.g., $param_azure_endpoint -> management.azure.com

        Delegates to _resolve_parameter_from_content (which tries both
        'default' and 'allowed_values') plus val() pattern handling.
        """
        if not host_pattern or not isinstance(host_pattern, str):
            return None

        # Check for parameter reference pattern ($param_xxx)
        param_match = re.search(r'\$param_(\w+)', host_pattern)
        if param_match:
            param_name = 'param_' + param_match.group(1)
            # _resolve_parameter_from_content tries default first, then allowed_values
            resolved = self._resolve_parameter_from_content(param_name)
            if resolved:
                return resolved

        # Check for val() function pattern - e.g., val($ds_flexera_api_hosts, "flexera")
        if 'val(' in host_pattern:
            pass  # handled by caller in the val() branch

        return None

    def _resolve_parameter_from_content(self, var_name):
        """
        Resolve a variable reference to its default value from parameter definitions.
        E.g., param_azure_endpoint -> management.azure.com

        Uses the _param_cache built at construction time to avoid repeated full-file scans.
        """
        if not var_name:
            return None
        return self._param_cache.get(var_name)

    def _determine_api_service(self, host, path=None):
        """Determine which service/cloud the API call is targeting based on the host.

        Returns:
            str: The service name (e.g., 'AWS', 'Azure', 'Flexera') or 'Unknown' if not recognized.
        """
        if not host:
            return 'Unknown'

        # Databricks uses dynamic workspace URLs; /api/2.0/ paths indicate Databricks
        if host == '{dynamic_host}' and path and '/api/2.0/' in path:
            return 'Databricks'

        for service, patterns in self.SERVICE_PATTERNS.items():
            for pattern in patterns:
                if re.search(pattern, host, re.IGNORECASE):
                    return service

        return 'Unknown'

    # ===== DATASOURCE PARSING =====

    def _extract_datasources(self):
        """Extract all datasource blocks from the policy template."""
        if self._datasources_cache is not None:
            return self._datasources_cache
        datasources = []
        lines = self.content.split('\n')

        i = 0
        while i < len(lines):
            line = lines[i]

            # Check if this line starts a datasource
            ds_match = re.match(r'datasource\s+"([^"]+)"\s+do\s*$', line)
            if ds_match:
                datasource_name = ds_match.group(1)
                datasource_lines = []
                i += 1
                depth = 1  # Track nesting depth

                # Collect lines until we find the matching 'end'
                in_heredoc = False
                while i < len(lines) and depth > 0:
                    current_line = lines[i]

                    # Track EOS heredoc boundaries to avoid counting do/end inside them
                    if in_heredoc:
                        if re.match(r'^EOS\s*$', current_line):
                            in_heredoc = False
                    else:
                        if re.search(r"<<-?'?EOS'?", current_line):
                            in_heredoc = True
                        # Ignore commented lines for depth tracking
                        elif not re.match(r'^\s*#', current_line):
                            # Check for nested 'do' statements
                            if re.search(r'\bdo\s*$', current_line):
                                depth += 1
                            # Check for 'end' statements
                            elif re.match(r'^\s*end\s*$', current_line):
                                depth -= 1
                                if depth == 0:
                                    break

                    datasource_lines.append(current_line)
                    i += 1

                datasources.append({
                    'name': datasource_name,
                    'body': '\n'.join(datasource_lines)
                })

            i += 1

        self._datasources_cache = datasources
        return datasources

    def _extract_request_info(self, datasource_body):
        """Extract request information from a datasource body."""
        request_info = {
            'has_request': False,
            'method': 'GET',  # Default method
            'host': None,
            'path': None,
            'script_name': None,
            'query_params': {},
            'body_params': {},
            'headers': {}
        }

        # Check if datasource has a request block OR uses run_script directly
        has_request_block = 'request do' in datasource_body
        has_direct_script = re.search(r'^\s*run_script\s+\$', datasource_body, re.MULTILINE)

        if not has_request_block and not has_direct_script:
            return request_info

        request_info['has_request'] = True

        # Extract HTTP verb/method
        verb_match = re.search(r'verb\s+"([^"]+)"', datasource_body, re.IGNORECASE)
        if verb_match:
            request_info['method'] = verb_match.group(1).upper()
        else:
            # Handle ternary expressions like: verb ds_parent_policy_terminated ? "DELETE" : "GET"
            ternary_match = re.search(r'\bverb\s+\w+\s*\?\s*"([^"]+)"\s*:\s*"([^"]+)"', datasource_body)
            if ternary_match:
                request_info['method'] = ternary_match.group(1).upper()

        # Extract host (including join pattern)
        host_match = re.search(r'host\s+join\(\[([^\]]+)\]\)', datasource_body)
        if host_match:
            join_content = host_match.group(1)

            try:
                # Extract quoted strings from the join array, but exclude strings inside function calls
                # First, temporarily replace val() calls with placeholders
                temp_content = re.sub(r'val\([^)]+\)', 'VAL_PLACEHOLDER', join_content)
                # Now extract string literals (these are the actual hostname parts)
                host_parts = re.findall(r'["\']([^"\']+)["\']', temp_content)
            except re.error as e:
                # If regex fails, skip this datasource
                return request_info

            # Extract variable names from the join array
            # Look for variable patterns: $param_region, val(iter_item, 'region'), etc.
            variables = []

            # Extract $param_xxx variables
            param_vars = re.findall(r'\$param_(\w+)', join_content)
            variables.extend(param_vars)

            # Extract val(iter_item, 'xxx') patterns
            val_vars = re.findall(r'val\(iter_item,\s*["\']([^"\']+)["\']', join_content)
            variables.extend(val_vars)

            # Extract other $variable patterns
            other_vars = re.findall(r'\$(\w+)', join_content)
            variables.extend([v for v in other_vars if not v.startswith('param_')])

            has_dynamic = len(variables) > 0 or 'iter_item' in join_content

            if has_dynamic:
                # Build host with semantic placeholders based on variable names
                if len(host_parts) > 1:
                    # Multiple parts - join with placeholders between them
                    host_with_vars = ''
                    var_idx = 0
                    for i, part in enumerate(host_parts):
                        host_with_vars += part
                        # Add placeholder between parts (except after last part)
                        if i < len(host_parts) - 1:
                            if var_idx < len(variables):
                                var_name = variables[var_idx]
                                # Map variable name to semantic placeholder
                                placeholder = self._get_semantic_placeholder(var_name)
                                var_idx += 1
                            else:
                                placeholder = '{dynamic}'
                            host_with_vars += placeholder
                    request_info['host'] = host_with_vars
                elif len(host_parts) == 1:
                    # Single part with dynamic variable
                    items = self._split_args_top_level(join_content)
                    if len(items) > len(host_parts):
                        # Has variables - add placeholders
                        if variables:
                            placeholder = self._get_semantic_placeholder(variables[0])
                        else:
                            placeholder = '{dynamic}'

                        if join_content.startswith('"') or join_content.startswith("'"):
                            # Starts with string: "ec2." + region + ...
                            request_info['host'] = host_parts[0] + placeholder
                        elif join_content.endswith('"') or join_content.endswith("'"):
                            # Ends with string: ... + region + ".amazonaws.com"
                            request_info['host'] = placeholder + host_parts[0]
                        else:
                            request_info['host'] = placeholder + '.' + host_parts[0]
                    else:
                        request_info['host'] = host_parts[0]
                else:
                    # No string parts found but has dynamic content
                    request_info['host'] = None
            else:
                # Static join - just concatenate
                request_info['host'] = ''.join(host_parts)
        else:
            # Try simple host pattern
            host_match = re.search(r'host\s+["\']([^"\']+)["\']', datasource_body)
            if host_match:
                request_info['host'] = host_match.group(1)
            else:
                # Try val() function pattern - e.g., host val($ds_flexera_api_hosts, "flexera")
                val_match = re.search(r'host\s+val\([^)]+\)', datasource_body)
                if val_match:
                    val_content = val_match.group(0)
                    # Check if it's val(iter_item, ...) - this means dynamic host from iteration
                    if 'iter_item' in val_content:
                        # This is iterating over data from previous datasource
                        # Try to infer the service from auth or other context
                        iter_field_m = re.search(r'iter_item,\s*["\']([^"\']+)["\']', val_content)
                        iter_host = (
                            self._resolve_iterate_field_from_script(datasource_body, iter_field_m.group(1))
                            if iter_field_m and 'auth $auth_flexera' in datasource_body else None
                        )
                        if iter_host == 'flexera_api_host':
                            request_info['host'] = iter_host
                        elif 'auth $auth_aws' in datasource_body:
                            # AWS authentication - likely S3 bucket host
                            request_info['host'] = '{bucket}.s3.amazonaws.com'
                        elif 'auth $auth_azure' in datasource_body or 'auth $auth_google' in datasource_body:
                            # Other cloud - use generic placeholder
                            request_info['host'] = '{dynamic_host}'
                        else:
                            # Unknown - use generic placeholder
                            request_info['host'] = '{dynamic_host}'
                    elif 'kubecost' in val_content.lower():
                        request_info['host'] = '{kubecost_host}'
                    elif 'flexera' in val_content.lower() or 'auth $auth_flexera' in datasource_body:
                        # This is a Flexera API call using dynamic host lookup
                        request_info['host'] = 'flexera_api_host'
                    elif 'auth $auth_aws' in datasource_body:
                        # Host comes from another datasource (e.g. an S3 bucket hostname)
                        request_info['host'] = '{bucket}.s3.amazonaws.com'
                    else:
                        request_info['host'] = '{dynamic_host}'
                else:
                    # Try bare variable pattern (e.g., host rs_optima_host, host rs_governance_host)
                    bare_var_match = re.search(r'host\s+(rs_\w+)', datasource_body)
                    if bare_var_match:
                        request_info['host'] = bare_var_match.group(1)
                    else:
                        # Try parameter reference pattern (e.g., host $param_azure_endpoint)
                        host_param_match = re.search(r'host\s+(\$\w+)', datasource_body)
                        if host_param_match:
                            param_ref = host_param_match.group(1)
                            resolved_host = self._extract_host_from_param(param_ref)
                            if resolved_host:
                                request_info['host'] = resolved_host
                            else:
                                # No default/allowed_values — try PARAM_NAME_TO_HOST
                                # inference based on the parameter name suffix alone.
                                # E.g. $param_s3_hostname → "{bucket}.s3.amazonaws.com"
                                param_name_only = re.sub(r'^\$+param_', '', param_ref)
                                for suffix, placeholder_host in self.PARAM_NAME_TO_HOST.items():
                                    if param_name_only.endswith(suffix):
                                        request_info['host'] = placeholder_host
                                        break

        # Extract path (including join pattern and simple quotes)
        path_match = re.search(r'path\s+join\(\[([^\]]+)\]\)', datasource_body)
        if path_match:
            try:
                join_content = path_match.group(1)

                # Parse the join array to maintain proper order of strings and val() calls
                # Split by comma but be careful with nested function calls and string literals.
                # String-literal awareness is required because some paths contain parentheses
                # inside quoted strings (e.g. "SecurityInsights(" in OperationsManagement paths),
                # which would otherwise corrupt the depth counter and cause parts to merge.
                parts = []
                current_part = ''
                depth = 0
                in_string = False
                string_char = None

                for char in join_content + ',':
                    if in_string:
                        current_part += char
                        if char == string_char:
                            in_string = False
                    elif char in ('"', "'"):
                        in_string = True
                        string_char = char
                        current_part += char
                    elif char in '([':
                        depth += 1
                        current_part += char
                    elif char in ')]':
                        depth -= 1
                        current_part += char
                    elif char == ',' and depth == 0:
                        part = current_part.strip()
                        if part:
                            parts.append(part)
                        current_part = ''
                    else:
                        current_part += char

                # Now process each part to extract strings or val() placeholders
                path_result = ''
                for part in parts:
                    part = part.strip()
                    # Check if it's a val(iter_item, "xxx") call
                    val_match = re.search(r'val\(iter_item,\s*["\']([^"\']+)["\']\)', part)
                    if val_match:
                        path_result += '{' + val_match.group(1) + '}'
                    else:
                        # Check if it's a quoted string
                        string_match = re.search(r'^["\']([^"\']+)["\']$', part)
                        if string_match:
                            path_result += string_match.group(1)
                        elif 'val(' in part:
                            # Other val() patterns (not iter_item) - use generic placeholder
                            path_result += '{dynamic}'
                        # Skip other patterns (variables, etc.)

                request_info['path'] = path_result

                # If path starts with '{id}' the datasource path is relative to the iterator's
                # resource ID (e.g. join([val(iter_item, "id"), "/configurations/", ...])).
                # Resolve the iterate parent's full ARM path and build the complete path.
                if path_result.startswith('{id}') and '/providers/' not in path_result:
                    iter_ds_m = re.search(r'\biterate\s+\$(ds_\w+)', datasource_body)
                    if iter_ds_m:
                        try:
                            parent_h, parent_p = self._trace_datasource_api(
                                iter_ds_m.group(1), 1, set()
                            )
                            if parent_h and parent_p and '/providers/' in (parent_p or ''):
                                rest = re.sub(r'^\{id\}', '', path_result)
                                request_info['path'] = parent_p.rstrip('/') + '/{id}' + rest
                        except Exception:
                            pass
            except Exception as e:
                if self.verbose:
                    print(f"  [WARN] path extraction failed for {self.file_path}: {e}")
                request_info['path'] = '/{dynamic}'
        else:
            # Try simple path pattern with single or double quotes
            path_match = re.search(r'path\s+["\']([^"\']+)["\']', datasource_body)
            if path_match:
                request_info['path'] = path_match.group(1)
            else:
                # Check for val() or other dynamic expressions - use placeholder
                path_val_match = re.search(r'path\s+(val\(|iter_item)', datasource_body)
                if path_val_match:
                    # When the field name hints at a known ARM resource type, synthesize the path.
                    arm_field_match = re.search(
                        r'path\s+val\s*\([^,]+,\s*["\'](\w+)["\']\s*\)', datasource_body)
                    # Use the class-level FIELD_TO_ARM_PATH constant (avoids re-defining
                    # the same dict each time this code path is reached)
                    if arm_field_match and arm_field_match.group(1) in self.FIELD_TO_ARM_PATH:
                        request_info['path'] = self.FIELD_TO_ARM_PATH[arm_field_match.group(1)]
                    elif arm_field_match and arm_field_match.group(1) == 'uri':
                        # 'uri' field not in FIELD_TO_ARM_PATH — try to trace back to the generating
                        # script and extract a sample URI path for permission inference.
                        uri_path = self._resolve_uri_field_from_iterate(datasource_body)
                        request_info['path'] = uri_path if uri_path else '/{dynamic}'
                    else:
                        iter_path = None
                        if arm_field_match and 'auth $auth_flexera' in datasource_body:
                            iter_path = self._resolve_iterate_field_from_script(datasource_body, arm_field_match.group(1))
                        request_info['path'] = iter_path if iter_path and iter_path.startswith('/') else '/{dynamic}'
                else:
                    request_info['path'] = '/'

        # Check for run_script in request
        script_match = re.search(r'run_script\s+\$([^,\s]+)', datasource_body)
        if script_match:
            request_info['script_name'] = script_match.group(1)

        # Extract query parameters (with double or single quotes, allow empty values)
        for query_match in re.finditer(
            r'''query\s+(?:"([^"]+)"|'([^']+)')\s*,\s*(?:"([^"]*)"|'([^']*)')''',
            datasource_body
        ):
            param_name = query_match.group(1) or query_match.group(2)
            param_value = query_match.group(3) if query_match.group(3) is not None else (query_match.group(4) or '')
            request_info['query_params'][param_name] = param_value
        # Also capture query directives with dynamic values (val(), variables, etc.)
        for query_match in re.finditer(r'query\s+["\']([^"\']+)["\']\s*,\s*(?!["\'])([^\n]+)', datasource_body):
            param_name = query_match.group(1)
            if param_name not in request_info['query_params']:
                request_info['query_params'][param_name] = '{dynamic}'

        # Extract headers (with double or single quotes)
        for header_match in re.finditer(r'header\s+["\']([^"\']+)["\']\s*,\s*["\']([^"\']+)["\']', datasource_body):
            header_name = header_match.group(1)
            header_value = header_match.group(2)
            request_info['headers'][header_name] = header_value

        return request_info

    # ===== SCRIPT PARSING =====

    def _extract_request_from_script(self, script_name):
        """Extract request information from a JavaScript script block.

        Scripts with `result "request"` explicitly declare themselves as HTTP
        request builders.  Scripts with other result names (e.g. "result") may
        still return an HTTP request dict — this is allowed in the PT language.
        The distinction is that data-transformation scripts assign their result
        to a collection operation (_.map, _.filter, _.each, etc.), while HTTP
        request scripts assign their result to a plain dict literal { host:..., path:... }.

        We allow both patterns through, but skip scripts that clearly only
        produce iterated collection results (the false positive is detected later
        if the script has no path: field).
        """
        # Find the script definition
        script_pattern = rf'script\s+"{script_name}".*?do\s+(.*?)\nend'
        script_match = re.search(script_pattern, self.content, re.DOTALL)

        if not script_match:
            return None

        script_body = script_match.group(1)

        # Extract the JavaScript code
        code_pattern = r'code\s+<<-[\'"]?EOS[\'"]?\s+(.*?)EOS'
        code_match = re.search(code_pattern, script_body, re.DOTALL)

        if not code_match:
            return None

        js_code = code_match.group(1)

        request_info = {
            'method': 'GET',
            'host': None,
            'path': None,
            'query_params': {},
            'body_params': {},
            'headers': {}
        }

        # Extract verb from JavaScript
        verb_match = re.search(r'verb:\s*["\']([^"\']+)["\']', js_code)
        if verb_match:
            request_info['method'] = verb_match.group(1).upper()
        else:
            # Handle ternary: verb: condition ? "DELETE" : "GET"
            ternary_match = re.search(r'\bverb:\s*\w+\s*\?\s*"([^"]+)"\s*:\s*"([^"]+)"', js_code)
            if ternary_match:
                request_info['method'] = ternary_match.group(1).upper()

        # Extract host from JavaScript
        # Look for the entire host line first
        # Handle array.join() pattern: [ "tagging.", region, ".amazonaws.com" ].join('')
        host_array_join_match = re.search(r'host:\s*\[\s*([^\]]+)\]\s*\.join\([^\)]*\)', js_code)
        if host_array_join_match:
            array_content = host_array_join_match.group(1)
            # Extract string literals
            strings = re.findall(r'["\']([^"\']+)["\']', array_content)
            # Extract variable names
            variables = re.findall(r'(?:,\s*)(\w+)(?:\s*,|\s*$)', array_content)

            if strings:
                # Build host with semantic placeholders
                host_with_vars = ''
                var_idx = 0
                for i, s in enumerate(strings):
                    # Don't strip dots from strings, just use as-is
                    host_with_vars += s
                    # Add placeholder between parts
                    if i < len(strings) - 1:
                        if var_idx < len(variables):
                            placeholder = self._get_semantic_placeholder(variables[var_idx])
                            var_idx += 1
                        else:
                            placeholder = '{dynamic}'
                        host_with_vars += placeholder
                request_info['host'] = host_with_vars
        else:
            # Fall back to simpler patterns
            host_line_match = re.search(r'host:\s*([^,\n]+)', js_code)
            if host_line_match:
                host_line = host_line_match.group(1).strip()

                # Check if this is a function call (e.g., get_host_by_region)
                if '(' in host_line and ')' in host_line:
                    # This is a function call - try to trace the function
                    func_match = re.search(r'function\s+(\w+)\s*\([^)]*\)\s*\{([^}]+)\}', js_code, re.DOTALL)
                    if func_match:
                        func_body = func_match.group(2)
                        # Collect all return expressions; prefer non-China (non-.cn) endpoints
                        all_returns = re.findall(r'return\s+([^;]+)', func_body)
                        # Prefer a return expression that doesn't contain a China TLD
                        return_expr = None
                        for ret in all_returns:
                            if '.cn' not in ret.lower():
                                return_expr = ret.strip()
                                break
                        if return_expr is None and all_returns:
                            return_expr = all_returns[0].strip()
                        if return_expr:
                            # Extract string literals from the return expression
                            strings = re.findall(r'["\']([^"\']+)["\']', return_expr)
                            # Extract variable names
                            variables = re.findall(r'\b(\w+)\s*\+', return_expr)

                            if strings:
                                # Build host with semantic placeholders
                                host_with_vars = ''
                                var_idx = 0
                                for i, s in enumerate(strings):
                                    s_clean = s.lstrip('.')
                                    host_with_vars += s_clean
                                    # Add placeholder between parts
                                    if i < len(strings) - 1:
                                        if var_idx < len(variables):
                                            placeholder = self._get_semantic_placeholder(variables[var_idx])
                                            var_idx += 1
                                        else:
                                            placeholder = '{dynamic}'
                                        host_with_vars += placeholder
                                request_info['host'] = host_with_vars
                            else:
                                # No strings found, use a generic pattern
                                request_info['host'] = '{region}.monitor.azure.com' if 'azure' in func_body.lower() else None
                # Check if this is a concatenated string (contains +)
                elif '+' in host_line:
                    # Strip dict-key accessors (e.g. ["region"]) so inner key names
                    # are not captured as string literals.
                    # e.g. "monitoring." + query["region"] + ".amazonaws.com" would
                    # otherwise capture "monitoring.", "region", ".amazonaws.com"
                    # instead of just "monitoring." and ".amazonaws.com".
                    dict_key_vars = re.findall(r'\w+\[["\'](\w+)["\']\]', host_line)
                    host_line_clean = re.sub(r'\[["\'][^"\']*["\']\]', '', host_line)
                    # Extract all string literals from the cleaned line
                    strings = re.findall(r'["\']([^"\']+)["\']', host_line_clean)
                    # Use dict-key variable names as placeholders if available,
                    # otherwise fall back to the + var + pattern.
                    variables = dict_key_vars if dict_key_vars else re.findall(r'\+\s*(\w+)\s*\+', host_line_clean)

                    if strings and len(strings) > 1:
                        # Join them with semantic placeholders between
                        parts = []
                        var_idx = 0
                        for i, s in enumerate(strings):
                            if i == 0:
                                parts.append(s.rstrip('.'))
                            elif i == len(strings) - 1:
                                parts.append(s.lstrip('.'))
                            else:
                                parts.append(s.strip('.'))

                            # Add placeholder between parts (except after last)
                            if i < len(strings) - 1:
                                if var_idx < len(variables):
                                    placeholder = self._get_semantic_placeholder(variables[var_idx])
                                    var_idx += 1
                                else:
                                    placeholder = '{dynamic}'
                                parts.append(placeholder)

                        request_info['host'] = '.'.join(parts)
                    elif strings:
                        host_str = strings[0]
                        # If the only string literal starts with '.', the variable before it was stripped;
                        # prepend a placeholder so the hostname is valid (e.g. "{id}.service-now.com").
                        if host_str.startswith('.') and '+' in host_line:
                            before_dot = re.search(r'(\w+)\s*\+', host_line)
                            ph = self._get_semantic_placeholder(before_dot.group(1)) if before_dot else '{id}'
                            host_str = ph + host_str
                        request_info['host'] = host_str
                else:
                    # Check if it's an object/array access pattern first (e.g., ds_flexera_api_hosts["flexera"])
                    if '[' in host_line and ']' in host_line:
                        # Extract the key being accessed
                        key_match = re.search(r'\["?([^"\]]+)"?\]', host_line)
                        if key_match:
                            key = key_match.group(1)
                            # If accessing with "flexera" key or similar, it's a Flexera API
                            if 'flexera' in key.lower() or 'flexera' in host_line.lower():
                                request_info['host'] = 'flexera_api_host'
                    # Check if it's a simple string literal
                    elif re.search(r'^["\'][^"\']+["\']$', host_line):
                        # Only match if the ENTIRE line is a quoted string
                        host_match = re.search(r'["\']([^"\']+)["\']', host_line)
                        if host_match:
                            request_info['host'] = host_match.group(1)
                    else:
                        # It's a variable reference - check if it's a Flexera built-in
                        var_name = host_line.strip()
                        if var_name in ['rs_optima_host', 'rs_governance_host']:
                            # These are Flexera built-in variables
                            request_info['host'] = var_name
                        else:
                            # Try to resolve it from script parameters or policy file
                            param_resolved = self._resolve_parameter_from_content(var_name)
                            if param_resolved:
                                request_info['host'] = param_resolved
                            elif 'turbonomic' in var_name.lower():
                                request_info['host'] = 'turbonomic_host'
                            else:
                                # Fix 1: look for a local variable assignment in the JS code.
                                # Pattern: var_name = "hostname.example.com"
                                # Safety guard: only apply when the JS code also contains
                                # a `path:` field, confirming this is an HTTP request builder
                                # and not a data transformation script that happens to name
                                # a return object field "host".
                                if re.search(r'\bpath\s*:', js_code) and re.search(r'\b(?:host|verb|auth)\s*:', js_code):
                                    local_assign = re.search(
                                        rf'\b{re.escape(var_name)}\s*=\s*["\']([^"\']+)["\']',
                                        js_code)
                                    # Fix 1b: ternary assignment, e.g.
                                    # var host = locationId == "global" ? "aiplatform.googleapis.com" : locationId + "-aiplatform.googleapis.com"
                                    # Prefer the branch that is a pure string literal (no
                                    # concatenation) since it represents the canonical/base
                                    # hostname; both branches typically resolve to the same
                                    # GCP service regardless of a regional prefix.
                                    ternary_assign = re.search(
                                        rf'\b{re.escape(var_name)}\s*=[^;\n]*\?\s*([^:]+):\s*([^;\n]+)',
                                        js_code)
                                    if local_assign:
                                        request_info['host'] = local_assign.group(1)
                                    elif ternary_assign:
                                        branch_a = ternary_assign.group(1).strip()
                                        branch_b = ternary_assign.group(2).strip()
                                        literal_only = re.compile(r'^["\'][^"\']+["\']$')
                                        for branch in (branch_a, branch_b):
                                            if literal_only.match(branch):
                                                request_info['host'] = branch.strip('"\'')
                                                break
                                        else:
                                            # Neither branch is a pure literal; fall back to
                                            # extracting string literals from either branch to
                                            # build a best-effort host with placeholders.
                                            strings = re.findall(r'["\']([^"\']+)["\']', branch_a + ' ' + branch_b)
                                            if strings:
                                                request_info['host'] = strings[0]
                                    else:
                                        # Fix 2: var_name might be declared in the script's
                                        # `parameters` clause (passed from run_script).
                                        # Find which positional index it occupies, then look
                                        # up the matching argument in the run_script call.
                                        params_match = re.search(
                                            r'^script\s+"' + re.escape(script_name) + r'".*?parameters\s+(.*?)\n',
                                            self.content, re.DOTALL | re.MULTILINE)
                                        if params_match:
                                            param_names = re.findall(r'"([^"]+)"', params_match.group(1))
                                            if var_name in param_names:
                                                param_idx = param_names.index(var_name)
                                                # Find the run_script call for this script in the PT.
                                                # group(1) starts with ", arg1, arg2, ..." so we strip
                                                # the leading ", " before splitting to avoid an
                                                # off-by-one error in the positional index.
                                                run_m = re.search(
                                                    r'run_script\s+\$' + re.escape(script_name) + r'\b(.*)',
                                                    self.content)
                                                if run_m:
                                                    args_str = run_m.group(1).lstrip(', ')
                                                    all_args = self._split_args_top_level(args_str)
                                                    if param_idx < len(all_args):
                                                        resolved = self._resolve_run_script_arg(all_args[param_idx])
                                                        if resolved:
                                                            request_info['host'] = resolved

        # Extract path from JavaScript - handle both simple strings and array joins
        # Try array join pattern first: [ "/v3/projects/", projectId, "/timeSeries:query" ].join('')
        # Use a pattern that tolerates inner brackets from object-property accesses like obj['key'].
        path_join_match = re.search(
            r'path:\s*\[((?:[^\[\]]|\[[^\[\]]*\])*)\]\s*\.join\([^\)]*\)', js_code)
        if path_join_match:
            path_parts_str = path_join_match.group(1)
            # Strip dict/array access brackets (e.g. ['subscriptionId'] or ["id"]) before
            # extracting string literals so inner keys are not mistaken for path segments.
            path_parts_clean = re.sub(r'\[["\'][^"\']*["\']\]', '', path_parts_str)
            # Extract string literals from the array
            strings = re.findall(r'["\']([^"\']+)["\']', path_parts_clean)
            # Extract variable names from the array
            variables = re.findall(r'(?:,\s*)(\w+)(?:\s*,|\s*$)', path_parts_clean)

            if strings:
                # Join them but replace variables with placeholders
                # Count commas to determine if there are variables
                parts_count = len(path_parts_clean.split(','))
                strings_count = len(strings)
                if parts_count > strings_count:
                    # Has variables - insert semantic placeholders
                    path_with_vars = ''
                    var_idx = 0

                    for i, s in enumerate(strings):
                        path_with_vars += s
                        # Add placeholder for variable between this and next string
                        if i < len(strings) - 1 or not (path_parts_str.strip().endswith('"') or path_parts_str.strip().endswith("'")):
                            # Use the unified _var_to_placeholder helper (consolidates all
                            # variable-name -> placeholder mappings in one place)
                            if var_idx < len(variables):
                                var_name = variables[var_idx]
                                placeholder = self._var_to_placeholder(var_name)
                                var_idx += 1
                            else:
                                placeholder = '{id}'
                            path_with_vars += placeholder

                    request_info['path'] = path_with_vars
                else:
                    request_info['path'] = ''.join(strings)
        else:
            # Check if path uses concatenation
            path_line_match = re.search(r'path:\s*([^,\n]+)', js_code)
            if path_line_match:
                path_line = path_line_match.group(1).strip()
                if '+' in path_line:
                    # Strip dict/array key accesses (e.g. obj["subscriptionId"]) so inner key names
                    # are not mistaken for path segments.
                    path_line_clean = re.sub(r'\[["\'][^"\']*["\']\]', '', path_line)
                    # Try concatenation pattern: "string" + variable + "string"
                    # Extract all string literals and variable names from the concatenation
                    strings = re.findall(r'["\']([^"\']+)["\']', path_line_clean)

                    # Also extract variable names to provide better placeholders
                    # Look for common variable patterns between the strings
                    variables = re.findall(r'\+\s*(\w+)\s*\+', path_line_clean)

                    if strings:
                        # Build path with placeholders for variables
                        # Use semantic placeholders based on variable names
                        path_with_vars = ''
                        var_idx = 0

                        # Check if the path expression starts with a variable (before the first string literal).
                        # e.g. "resource_id + \"/providers/...\"" — the leading variable would be dropped
                        # by the string extraction, so prepend its placeholder explicitly.
                        leading_var_m = re.match(r'^(\w+)\s*\+', path_line_clean)
                        if leading_var_m and not path_line_clean.lstrip().startswith(('"', "'")):
                            leading_ph = self._var_to_placeholder(leading_var_m.group(1)) or '{id}'
                            path_with_vars = leading_ph

                        for i, s in enumerate(strings):
                            path_with_vars += s
                            # Add placeholder for variable between this and next string
                            if i < len(strings) - 1 or not (path_line.strip().endswith('"') or path_line.strip().endswith("'")):
                                # Use the unified _var_to_placeholder helper
                                if var_idx < len(variables):
                                    var_name = variables[var_idx]
                                    placeholder = self._var_to_placeholder(var_name)
                                    var_idx += 1
                                else:
                                    placeholder = '{id}'
                                path_with_vars += placeholder

                        request_info['path'] = path_with_vars
                else:
                    # Simple string literal
                    path_match = re.search(r'["\']([^"\']+)["\']', path_line)
                    if path_match:
                        request_info['path'] = path_match.group(1)

        # Fallback: if path is still unresolved but path_line was a variable name,
        # search the JS body for any direct assignments to that variable.
        if 'path' not in request_info and path_line_match:
            path_var = path_line_match.group(1).strip()
            if re.match(r'^\w+$', path_var):  # simple identifier, not a string or expression
                # Collect all `varname = "/..."` assignments (including inside if/else blocks)
                assign_matches = re.findall(
                    rf'\b{re.escape(path_var)}\s*=\s*["\']([^"\']+)["\']', js_code)
                if assign_matches:
                    request_info['path'] = assign_matches[0]

        # Extract query_params object from JavaScript
        query_params_match = re.search(r'query_params:\s*\{([^}]+)\}', js_code, re.DOTALL)
        if query_params_match:
            params_str = query_params_match.group(1)
            # Match both quoted keys ("key": "value") and unquoted JS keys (key: "value").
            # Values may be empty strings.
            param_pattern = r'(?:["\']([^"\']+)["\']\s*|(\w+)\s*):\s*["\']([^"\']*)["\']'
            for param_match in re.finditer(param_pattern, params_str):
                key = param_match.group(1) or param_match.group(2)
                value = param_match.group(3)
                if key:
                    request_info['query_params'][key] = value

        # Fallback: also look for Action in variable-assigned query_params dicts
        # Handles: query_params = { "Action": "DescribeVolumes", ... }
        if 'Action' not in request_info['query_params']:
            action_match = re.search(r'"Action"\s*:\s*"([^"]+)"', js_code)
            if action_match:
                request_info['query_params']['Action'] = action_match.group(1)

        # Extract body_fields object from JavaScript (handle multiple occurrences for conditional requests)
        for body_fields_match in re.finditer(r'body_fields:\s*\{([^}]+)\}', js_code, re.DOTALL):
            params_str = body_fields_match.group(1)
            # Extract key-value pairs
            param_pattern = r'["\']([^"\']+)["\']'
            keys = re.findall(param_pattern, params_str)
            if keys:
                for key in keys:
                    request_info['body_params'][key] = '{dynamic}'

        # Extract body with JSON.stringify
        body_match = re.search(r'body:\s*JSON\.stringify\(\{([^}]+)\}\)', js_code)
        if body_match:
            params_str = body_match.group(1)
            # Extract key-value pairs
            param_pattern = r'["\']([^"\']+)["\']'
            keys = re.findall(param_pattern, params_str)
            if keys:
                for key in keys:
                    request_info['body_params'][key] = '{dynamic}'

        # Extract headers from JavaScript (e.g., "headers": { "X-Amz-Target": "..." })
        headers_match = re.search(r'["\']?headers["\']?\s*:\s*\{([^}]+)\}', js_code, re.DOTALL)
        if headers_match:
            headers_str = headers_match.group(1)
            # Extract key-value pairs from headers object
            header_pairs = re.findall(r'["\']([^"\']+)["\']\s*:\s*["\']([^"\']+)["\']', headers_str)
            for key, value in header_pairs:
                request_info['headers'][key] = value

        # When host couldn't be extracted, infer from auth field in the JS request object.
        if not request_info['host']:
            js_auth_match = re.search(r'\bauth:\s*["\'](\w+)["\']', js_code)
            if js_auth_match and 'aws' in js_auth_match.group(1).lower():
                # Use the class-level S3_OPERATION_QUERY_KEYS constant (avoids duplication
                # with the identical check in _aws_permission)
                if request_info['query_params'].keys() & self.S3_OPERATION_QUERY_KEYS:
                    request_info['host'] = '{bucket}.s3.amazonaws.com'
                else:
                    request_info['host'] = 'amazonaws.com'

        return request_info

    def _extract_fields_from_processing_script(self, datasource_body):
        """Find fields accessed from an API response by downstream processing scripts.

        Scans the datasource body for run_script references, then delegates to
        _extract_fields_from_script for each script found.

        NOTE: In practice this method almost never produces useful results, because
        most data-transformation scripts access fields via local variable names (e.g.
        ``item['id']``) that are not distinguished from the request-script patterns
        searched by _extract_fields_from_script. It is retained for completeness but
        should not be relied upon for accurate field coverage.

        Args:
            datasource_body: The raw text of the datasource block.

        Returns:
            List of field name strings (may be empty).
        """
        fields = []

        # Look for patterns where the datasource is passed to a run_script after the request
        # This indicates the response is being processed
        # Pattern: datasource "ds_name" do ... end followed by another datasource that processes it

        # Find scripts that reference this datasource's output
        # Common patterns:
        # - entry['field_name'] or entry["field_name"]
        # - item['field_name'] or item["field_name"]
        # - result['field_name'] or result["field_name"]
        # - .pluck('field_name')

        # Look for JavaScript field access patterns in associated scripts
        script_refs = re.findall(r'run_script\s+\$(\w+)', datasource_body)

        for script_ref in script_refs:
            script_fields = self._extract_fields_from_script(script_ref)
            fields.extend(script_fields)

        return fields

    def _extract_fields_from_script(self, script_name):
        """Extract field names accessed inside a named JavaScript script block.

        Scans the script's EOS code block for common field-access patterns such
        as entry["field"], item["field"], and .pluck("field"). Results are
        deduplicated and filtered to exclude generic loop variable names.

        Args:
            script_name: The name of the script block to look up.

        Returns:
            List of unique field name strings (may be empty if script not found).
        """
        fields = []

        # Find the script definition
        script_pattern = rf'script\s+"{script_name}".*?do\s+(.*?)\nend'
        script_match = re.search(script_pattern, self.content, re.DOTALL)

        if not script_match:
            return fields

        script_body = script_match.group(1)

        # Extract the JavaScript code
        code_pattern = r'code\s+<<-[\'"]?EOS[\'"]?\s+(.*?)EOS'
        code_match = re.search(code_pattern, script_body, re.DOTALL)

        if not code_match:
            return fields

        js_code = code_match.group(1)

        # Extract field access patterns
        # Patterns like: entry['fieldName'], item["fieldName"], result['fieldName']
        field_patterns = [
            r'(?:entry|item|result|metric|instance|data|col_item|response|obj)\[["\']([^"\']+)["\']\]',
            r'\.pluck\(["\']([^"\']+)["\']\)',
            # Also catch dot notation for nested objects
            r'(?:entry|item|result|metric|instance|data)\.(\w+)',
        ]

        seen_fields = set()
        for pattern in field_patterns:
            for match in re.finditer(pattern, js_code):
                field_name = match.group(1)
                # Filter out common programming keywords and loop variables
                if field_name not in ['i', 'j', 'k', 'index', 'length', 'key', 'value', 'each', 'map', 'forEach']:
                    if field_name not in seen_fields:
                        fields.append(field_name)
                        seen_fields.add(field_name)

        return fields

    def _extract_fields(self, datasource_body):
        """Extract fields from the result block of a datasource."""
        fields = []

        # Find result block - need to handle nested do/end
        result_start = datasource_body.find('result do')
        if result_start == -1:
            return fields

        # Extract the result block with proper nesting
        lines = datasource_body[result_start:].split('\n')
        result_lines = []
        depth = 0
        started = False

        for line in lines:
            if not started and 'result do' in line:
                started = True
                depth = 1
                continue

            if started:
                if re.search(r'\bdo\s*$', line):
                    depth += 1
                elif re.match(r'^\s*end\s*$', line):
                    depth -= 1
                    if depth == 0:
                        break
                result_lines.append(line)

        result_body = '\n'.join(result_lines)

        # Extract field definitions with xpath
        # Pattern: field "fieldName", xpath(col_item, "XPathValue")
        xpath_pattern = r'field\s+"([^"]+)",\s+xpath\([^,]+,\s+"([^"]+)"\)'
        for match in re.finditer(xpath_pattern, result_body):
            field_name = match.group(1)
            xpath_value = match.group(2)
            # Clean up XPath notation - remove leading // and convert paths to field names
            # Examples:
            #   //LocationConstraint -> LocationConstraint
            #   //PublicAccessBlockConfiguration/BlockPublicAcls -> BlockPublicAcls
            #   //VersioningConfiguration/Status -> Status
            clean_field = xpath_value.lstrip('/')
            # If it's a path with /, take the last segment (the actual field name)
            if '/' in clean_field:
                clean_field = clean_field.split('/')[-1]
            fields.append(clean_field)  # Use the cleaned field name

        # Extract field definitions with jmes_path
        # Pattern: field "fieldName", jmes_path(col_item, "jmesPath")
        jmes_pattern = r'field\s+"([^"]+)",\s+jmes_path\([^,]+,\s+"([^"]+)"\)'
        for match in re.finditer(jmes_pattern, result_body):
            field_name = match.group(1)
            jmes_path = match.group(2)
            # Extract the actual field name from jmes_path
            # e.g., "dimensions.vendor_account" -> "vendor_account"
            # e.g., "aws.accountId" -> "accountId"
            # e.g., "values[*]" -> "values"
            # Handle array notation
            if '[' in jmes_path:
                # Extract base field before array notation
                base_field = jmes_path.split('[')[0]
                if base_field:
                    fields.append(base_field)
                else:
                    fields.append(jmes_path)
            else:
                path_parts = jmes_path.split('.')
                if len(path_parts) > 1:
                    api_field = path_parts[-1]
                else:
                    api_field = jmes_path
                fields.append(api_field)

        # Extract field definitions with val()
        # Pattern: field "fieldName", val(...)
        # These typically reference iterator or parameter values, not API responses
        # We'll skip these as they're not from the API response

        return fields

    def _build_endpoint_url(self, request_info):
        """Build the full endpoint URL from request information."""
        if not request_info.get('host'):
            return None

        host = request_info['host']
        path = request_info.get('path', '/')

        # Skip malformed Monthly/ hosts (broken Flexera CBI URLs with no real hostname)
        if host.startswith('Monthly'):
            return None

        # Wrap policy language constructs in curly braces
        policy_variables = ['rs_optima_host', 'rs_governance_host', 'flexera_api_host', 'turbonomic_host', 'rs_org_id', 'rs_project_id']
        for var in policy_variables:
            if var in host:
                host = host.replace(var, f'{{{var}}}')

        # Ensure path starts with /
        if not path.startswith('/'):
            path = '/' + path

        # Replace empty path segments with placeholders
        # Pattern: /orgs// or /orgs/{dynamic}/ -> /orgs/{org}/
        path = re.sub(r'/orgs/(?:\{dynamic\}|)/(?!$)', '/orgs/{org}/', path)
        path = re.sub(r'/projects/(?:\{dynamic\}|)/(?!$)', '/projects/{project}/', path)
        path = re.sub(r'/billing_centers/(?:\{dynamic\}|)/(?!$)', '/billing_centers/{billing_center}/', path)
        path = re.sub(r'/subscriptions/(?:\{dynamic\}|)/(?!$)', '/subscriptions/{subscription}/', path)
        path = re.sub(r'/resourceGroups/(?:\{dynamic\}|)/(?!$)', '/resourceGroups/{resource_group}/', path)

        # Replace generic double slashes with {id}
        path = re.sub(r'//+', '/{id}/', path)

        # Clean up multiple slashes that might have been created
        path = re.sub(r'/+', '/', path)

        # Build URL
        url = f"https://{host}{path}"

        # Add query parameters if any
        if request_info.get('query_params'):
            params = []
            for key, value in request_info['query_params'].items():
                params.append(f"{key}={value}")
            if params:
                url += "?" + "&".join(params)

        return url


    def _get_url_path(self, endpoint):
        """Extract the path portion of a URL, handling various edge cases.

        Returns:
            The path portion of the URL (empty string if no path or just '/')
        """
        # Parse URL to get just the path component
        parsed = urllib.parse.urlparse(endpoint)
        path = parsed.path

        # Normalize: empty or '/' becomes ''
        if not path or path == '/':
            return ''

        # Remove trailing slash
        if path.endswith('/'):
            path = path[:-1]

        return path

    def _format_resource_name(self, name):
        """Format a resource name to be human-readable.

        Converts kebab-case, snake_case, camelCase to Title Case.
        """
        # (re is already imported at module level --- no local import needed)
        # Convert camelCase to spaces
        name = re.sub(r'([a-z])([A-Z])', r'\1 \2', name)
        # Replace separators with spaces
        name = name.replace('-', ' ').replace('_', ' ')
        # Capitalize each word
        words = name.split()
        return ' '.join(word.capitalize() for word in words)

    def _get_generic_operation_from_method(self, method):
        """Get a generic operation name based on HTTP method.

        Args:
            method: HTTP method (GET, POST, PUT, DELETE, PATCH, etc.)

        Returns:
            Generic operation name like 'Get Resource', 'Create Resource', etc.
        """
        method_upper = method.upper()
        if method_upper == 'GET':
            return 'Get Resource'
        elif method_upper == 'POST':
            return 'Create Resource'
        elif method_upper in ('PUT', 'PATCH'):
            return 'Update Resource'
        elif method_upper == 'DELETE':
            return 'Delete Resource'
        else:
            return f'{method_upper} Resource'

    def _default_operation_from_path(self, path, method):
        """Extract a human-readable operation name from a URL path using the HTTP method.

        Shared fallback used by multiple service branches in _extract_operation_name when
        no service-specific logic applies. Filters out placeholder segments and version
        strings, then delegates to _format_operation_from_method.
        """
        if not path:
            return self._get_generic_operation_from_method(method)
        segments = [
            s for s in path.split('/') if s
            and '{' not in s.lower()
            and not re.match(r'^v\d', s, re.IGNORECASE)
            and s not in ('beta', 'alpha')
            and s.lower() not in self.SKIP_PLACEHOLDERS
        ]
        if segments:
            return self._format_operation_from_method(method, segments[-1])
        return self._get_generic_operation_from_method(method)

    def _extract_operation_name(self, endpoint, method, api_service, request_info):
        """Extract a human-readable operation name from the endpoint and request information.

        Returns the operation being performed (e.g., 'List VirtualNetworkGateways', 'ListAccounts').
        """
        # AWS: Extract from X-Amz-Target header
        if api_service == 'AWS':
            if request_info.get('headers'):
                for key, value in request_info['headers'].items():
                    if key.lower() == 'x-amz-target':
                        # Format: "AWSOrganizationsV20161128.ListAccounts"
                        if '.' in value:
                            operation = value.split('.')[-1]
                            return operation

            # Check for Action query parameter (only for query-action style AWS services)
            if '?Action=' in endpoint or '&Action=' in endpoint:
                # Only use Action= for services that natively use query-action API style
                _op_host = urllib.parse.urlparse(endpoint).netloc
                _op_svc = self._aws_service_from_host(_op_host) if _op_host else None
                if _op_svc in self.AWS_QUERY_ACTION_SERVICES:
                    parsed = urllib.parse.urlparse(endpoint)
                    params = urllib.parse.parse_qs(parsed.query)
                    if 'Action' in params:
                        action = params['Action'][0]
                        return action

            # For AWS S3, check for operations in query parameters
            # Query params can be in the URL or in request_info
            parsed_url = urllib.parse.urlparse(endpoint)
            path = parsed_url.path

            # Combine query params from URL and request_info
            params_dict = {}
            if parsed_url.query:
                params_dict.update(urllib.parse.parse_qs(parsed_url.query))
            if request_info.get('query_params'):
                # Add query params from request_info (these are single values, not lists)
                for k, v in request_info['query_params'].items():
                    params_dict[k] = [v] if v else ['']

            # Check if it's an S3 bucket operation (path contains bucket name or is simple)
            # Common S3 query parameters that indicate operations.
            # Guard: only fire when the endpoint is actually an S3 host; otherwise
            # query params like MaxItems=1 or Qualifier=... on Lambda/EC2/etc. endpoints
            # would be misidentified as S3 bucket operations.
            _op_host_s3 = parsed_url.netloc.lower() if endpoint else ''
            if 's3' in _op_host_s3 or '{bucket}' in _op_host_s3:
                s3_ops = self.RESOURCE_MAPPINGS.get('AWS', {})
                for param_key in params_dict.keys():
                    param_lower = param_key.lower()
                    if param_lower in s3_ops:
                        return f'Get Bucket {s3_ops[param_lower]}'
                    # Handle special S3 operations
                    elif param_lower == 'intelligent-tiering':
                        return 'Get Bucket Intelligent Tiering Configuration'
                    # If no mapping, use the parameter name itself (but skip common filters and AWS action params)
                    elif param_lower not in ['maxkeys', 'prefix', 'delimiter', 'marker', 'api-version', 'view', 'action', 'version', 'filter']:
                        return f'Get Bucket {self._format_resource_name(param_key)}'

            # If path is just hostname or '/', and no useful query params
            if not path or path == '/' or path == '/{name}':
                # If no useful query params, it's a bucket list operation
                return 'List Buckets'

            # Fallback: Try to infer from URL path
            if path.endswith('/'):
                path = path[:-1]

            # Check if it's an S3 object operation (path has multiple segments with placeholders)
            path_segments = [s for s in path.split('/') if s]
            placeholder_count = sum(1 for s in path_segments if '{' in s)

            # If path has 2+ placeholders (e.g., /{bucket}/{key}), it's likely an object operation
            if placeholder_count >= 2:
                # Check if there's a query parameter that indicates the operation
                if params_dict:
                    for param_key in params_dict.keys():
                        param_lower = param_key.lower()
                        if param_lower == 'uploadid':
                            return 'List Multipart Upload Parts'
                        elif param_lower not in ['maxkeys', 'prefix', 'delimiter', 'marker', 'api-version', 'view']:
                            return f'Get Object {self._format_resource_name(param_key)}'
                # No query params, assume it's getting the object
                return 'Get Object'

            segments = [s for s in path.split('/') if s and '{' not in s.lower()]
            # Filter out placeholder segments
            segments = [s for s in segments if s.lower() not in self.SKIP_PLACEHOLDERS]
            if segments:
                resource = segments[-1]
                # Check if it's a known abbreviation
                if resource.lower() in self.RESOURCE_MAPPINGS.get('AWS', {}):
                    resource = self.RESOURCE_MAPPINGS['AWS'][resource.lower()]
                    return f'Get {resource}'
                # PascalCase last segment is an action name (e.g. /DescribeSavingsPlans) —
                # return it directly rather than mangling it through word-split + verb prefix.
                if re.match(r'^[A-Z][a-zA-Z]+$', resource) and re.search(r'[a-z][A-Z]', resource):
                    return resource
                return self._format_operation_from_method(method, resource)

        # Azure: Extract from URL path
        elif api_service == 'Azure':
            # Parse Azure REST API URLs
            # Format: /subscriptions/{id}/providers/Microsoft.Network/virtualNetworkGateways
            path = self._get_url_path(endpoint)

            # Check if it's Azure Storage (blob.core.windows.net, etc.)
            if 'blob.core.windows.net' in endpoint or 'file.core.windows.net' in endpoint or 'queue.core.windows.net' in endpoint or 'table.core.windows.net' in endpoint:
                # Azure Storage APIs use 'restype' and 'comp' parameters
                parsed = urllib.parse.urlparse(endpoint)
                params_dict = {}
                if parsed.query:
                    params_dict.update(urllib.parse.parse_qs(parsed.query))
                if request_info.get('query_params'):
                    for k, v in request_info['query_params'].items():
                        params_dict[k] = [v] if v else ['']

                if 'restype' in params_dict:
                    restype = params_dict['restype'][0] if params_dict['restype'] else ''
                    comp = params_dict.get('comp', [''])[0]
                    if comp:
                        return f'List {self._format_resource_name(restype)} {self._format_resource_name(comp)}'
                    return f'List {self._format_resource_name(restype)}'

                # Infer from path
                if path:
                    # Path like /{container} for blob storage
                    return f'{method.upper()} Storage'

            # Handle fully dynamic or empty paths
            if not path or path == '{dynamic}':
                # Check query parameters for operation hints (both in URL and request_info)
                parsed = urllib.parse.urlparse(endpoint)
                params_dict = {}
                if parsed.query:
                    params_dict.update(urllib.parse.parse_qs(parsed.query))
                if request_info.get('query_params'):
                    for k, v in request_info['query_params'].items():
                        params_dict[k] = [v] if v else ['']

                # Azure Storage APIs use 'restype' and 'comp' parameters
                if 'restype' in params_dict:
                    restype = params_dict['restype'][0] if params_dict['restype'] else ''
                    comp = params_dict.get('comp', [''])[0]
                    if comp:
                        return f'List {self._format_resource_name(restype)} {self._format_resource_name(comp)}'
                    return f'List {self._format_resource_name(restype)}'

                # No useful info, return generic based on method
                method_upper = method.upper()
                if method_upper == 'GET':
                    return 'List Resources'
                elif method_upper == 'POST':
                    return 'Create Resource'
                elif method_upper in ('PUT', 'PATCH'):
                    return 'Update Resource'
                elif method_upper == 'DELETE':
                    return 'Delete Resource'
                else:
                    return f'{method_upper} Resource'

            # Look for provider resources
            if '/providers/' in path:
                # Extract everything after the last provider
                after_provider = path.split('/providers/')[-1]
                segments = after_provider.split('/')

                # Find the resource type (skip Microsoft.*, get the actual resource)
                for i, seg in enumerate(segments):
                    if '.' in seg:  # Skip Microsoft.Network, etc.
                        continue
                    if seg and '{' not in seg.lower() and seg.lower() not in self.SKIP_PLACEHOLDERS:
                        # This is the resource type
                        return self._format_operation_from_method(method, seg)

            # Fallback: Use last non-variable segment
            segments = [s for s in path.split('/') if s and '{' not in s.lower()]
            # Filter out placeholder segments
            segments = [s for s in segments if s.lower() not in self.SKIP_PLACEHOLDERS]
            if segments:
                resource = segments[-1]
                return self._format_operation_from_method(method, resource)

        # GCP: Extract from URL path
        elif api_service == 'GCP':
            path = self._get_url_path(endpoint)

            # Handle fully dynamic or empty paths - use HTTP method as fallback
            if not path or path == '{dynamic}':
                return self._get_generic_operation_from_method(method)

            # GCP often uses :operation patterns (e.g., /projects:search)
            if path and ':' in path.split('/')[-1]:  # Check only the last segment
                last_segment = path.split('/')[-1]
                resource, operation = last_segment.split(':', 1)
                # Format: "Search Projects"
                operation_name = operation.title().replace('_', ' ')
                resource_name = resource.title().replace('_', ' ')
                return f'{operation_name} {resource_name}'

            # Determine if the last path segment was a placeholder (single-resource GET)
            raw_segments = [s for s in path.split('/') if s]
            last_raw = raw_segments[-1] if raw_segments else ''
            is_single_resource_get = ('{' in last_raw) and method.upper() == 'GET'

            segments = [s for s in path.split('/') if s and '{' not in s.lower() and not re.match(r'^v\d', s, re.IGNORECASE) and s not in ('beta', 'alpha')]
            # Filter out placeholder segments
            segments = [s for s in segments if s.lower() not in self.SKIP_PLACEHOLDERS]
            if segments:
                resource = segments[-1]
                # Check if it's a known GCP abbreviation
                if resource.lower() in self.RESOURCE_MAPPINGS.get('GCP', {}):
                    resource = self.RESOURCE_MAPPINGS['GCP'][resource.lower()]
                    # Already in final form (e.g., 'Buckets'), just add method prefix
                    method_upper = method.upper()
                    if method_upper == 'GET':
                        if is_single_resource_get:
                            singular = resource.rstrip('s') if resource.endswith('s') else resource
                            return f'Describe {singular}'
                        return f'List {resource}'
                    elif method_upper == 'POST':
                        return f'Create {resource}'
                    elif method_upper in ('PUT', 'PATCH'):
                        return f'Update {resource}'
                    elif method_upper == 'DELETE':
                        return f'Delete {resource}'
                    else:
                        return f'{method_upper} {resource}'
                if is_single_resource_get:
                    # Build a singular form of the resource name for "Describe X"
                    clean = re.sub(r'([a-z])([A-Z])', r'\1 \2', resource).replace('-', ' ').replace('_', ' ')
                    words = clean.split()
                    clean = ' '.join(w.capitalize() for w in words)
                    singular = clean.rstrip('s') if clean.endswith('s') else clean
                    return f'Describe {singular}'
                return self._format_operation_from_method(method, resource)

        # Flexera: Extract from URL path
        elif api_service == 'Flexera':
            path = self._get_url_path(endpoint)

            # Handle fully dynamic or empty paths - use HTTP method as fallback
            if not path or path == '{dynamic}':
                return self._get_generic_operation_from_method(method)

            # Special handling for bill-analysis API
            if '/bill-analysis/' in path and '/costs/' in path:
                # Handle /costs/aggregated and /costs/select patterns
                if '/costs/aggregated' in path:
                    return 'Request Aggregated Costs'
                elif '/costs/select' in path:
                    return 'Request Selected Costs'

            segments = [s for s in path.split('/') if s and '{' not in s.lower() and not re.match(r'^v\d', s, re.IGNORECASE) and s not in ('beta', 'alpha')]
            # Filter out placeholder segments
            segments = [s for s in segments if s.lower() not in self.SKIP_PLACEHOLDERS]
            if segments:
                resource = segments[-1]
                # Clean up common patterns
                resource = resource.replace('-', ' ').replace('_', ' ')
                return self._format_operation_from_method(method, resource)


        # Oracle: Extract from URL path
        elif api_service == 'Oracle':
            path = self._get_url_path(endpoint)
            segments = [s for s in path.split('/') if s and '{' not in s.lower()] if path else []
            segments = [s for s in segments if s.lower() not in self.SKIP_PLACEHOLDERS]
            if segments:
                resource = segments[-1]
                # Check if it's a known Oracle abbreviation
                if resource.lower() in self.RESOURCE_MAPPINGS.get('Oracle', {}):
                    resource = self.RESOURCE_MAPPINGS['Oracle'][resource.lower()]
                return self._format_operation_from_method(method, resource)
            return self._get_generic_operation_from_method(method)

        # GitHub: Extract from URL path
        elif api_service == 'GitHub':
            if 'raw.githubusercontent.com' in endpoint:
                return 'Get Raw Content'
            return self._default_operation_from_path(self._get_url_path(endpoint), method)

        # Default: Extract from URL path
        else:
            return self._default_operation_from_path(self._get_url_path(endpoint), method)

        # Ultimate fallback - use HTTP method to provide generic operation
        return self._get_generic_operation_from_method(method)

    # ===== PERMISSION RESOLUTION =====
    # ------------------------------------------------------------------ #
    #  IAM permission resolution                                           #
    # ------------------------------------------------------------------ #

    def _determine_api_permission(self, endpoint, method, api_service, request_info, operation):
        """Return the IAM permission string for an API call, or None if undetermined.

        For Flexera API calls the value is the name of the Flexera IAM role needed
        to make the call rather than a permission.
        """
        if api_service == 'AWS':
            return self._aws_permission(endpoint, method, request_info, operation)
        elif api_service == 'Azure':
            return self._azure_permission(endpoint, method, request_info, operation)
        elif api_service == 'GCP':
            return self._gcp_permission(endpoint, method, request_info, operation)
        elif api_service == 'Flexera':
            return self._flexera_role(endpoint, method)
        return None

    def _flexera_role(self, endpoint, method):
        """Return the Flexera IAM role needed for a Flexera API call, or None if undetermined."""
        match = re.match(r'https?://([^/?]+)([^?]*)', endpoint or '')
        if not match:
            return None
        host, path = match.group(1), match.group(2) or '/'
        if host not in self.FLEXERA_API_HOSTS and not self.FLEXERA_OTHER_HOSTS_RE.match(host):
            return None
        method = (method or '').upper()
        rule = next(((role, perms, override) for methods, path_re, role, perms, override in self.FLEXERA_ROLE_RULES
                     if method in methods and path_re.search(path)), None)
        spec_op = self._openapi_operation(method, path)
        if not spec_op or not spec_op['permissions']:
            return rule[0] if rule else None
        if rule and rule[2]:
            if set(rule[1]) != set(spec_op['permissions']):
                self.FLEXERA_OPENAPI_OVERRIDES.add((method, spec_op['path'], tuple(sorted(rule[1])), tuple(spec_op['permissions'])))
            return rule[0]

        required = set(spec_op['permissions'])
        if rule and rule[1] and set(rule[1]) != required:
            self.FLEXERA_OPENAPI_CONFLICTS.add((method, spec_op['path'], tuple(sorted(rule[1])), tuple(sorted(required))))
        # Keep the rule's pinned role when it is a role that satisfies what the spec requires
        if rule and rule[0] in self.FLEXERA_IAM_ROLES and required <= self.FLEXERA_IAM_ROLES[rule[0]]:
            return rule[0]
        role = _least_privileged_roles(required, self.FLEXERA_IAM_ROLES)
        if role is None:
            self.FLEXERA_OPENAPI_CONFLICTS.add((method, spec_op['path'], 'no role grants', tuple(sorted(required))))
            return rule[0] if rule else None
        return role

    def _openapi_operation(self, method, path):
        """Return the OpenAPI spec operation for a Flexera API method and path, or None."""
        for op in self.FLEXERA_OPENAPI_OPS:
            if op['method'] == method and op['regex'].match(path):
                return op
        return None

    def _aws_service_from_host(self, host):
        """Map an AWS hostname to its IAM service prefix.

        Inspects the first subdomain segment of the host to identify the AWS
        service using AWS_HOST_TO_SERVICE. Falls back to the second subdomain
        segment when the first is the generic "api" prefix (e.g. SageMaker's
        "api.sagemaker.<region>.amazonaws.com" form). Returns None for unknown
        services, "s3" for S3 virtual-hosted / path-style URLs, None for API
        Gateway execute-api endpoints, and the sentinel "__bare__" for the bare
        amazonaws.com host (which needs Version= query-param inference).

        Args:
            host: Hostname string (may include {placeholder} segments).

        Returns:
            IAM service prefix string, "s3", "__bare__", or None.
        """
        if not host:
            return None

        # S3 virtual-hosted / path-style detection
        if '.s3.' in host or host.startswith('s3.') or host.startswith('s3-'):
            return 's3'

        if 'execute-api' in host:
            return None

        # Bare amazonaws.com — return sentinel; caller will infer from Version= param
        if host in ('amazonaws.com',):
            return '__bare__'

        # Strip placeholder braces, then look up the first subdomain in the class table
        first_subdomain = host.split('.')[0].strip('{}')
        mapped = self.AWS_HOST_TO_SERVICE.get(first_subdomain)
        if mapped:
            return mapped

        # Some AWS services expose an "api.<service>.<region>.amazonaws.com" form
        # (e.g. SageMaker inference/runtime endpoints: api.sagemaker.<region>.amazonaws.com).
        # Fall back to the second label when the first is the generic "api" prefix.
        if first_subdomain == 'api':
            parts = host.split('.')
            if len(parts) > 1:
                return self.AWS_HOST_TO_SERVICE.get(parts[1].strip('{}'))

        return None

    def _aws_infer_service_from_version(self, endpoint):
        """Infer the AWS service from the Version= query parameter.

        Some AWS services expose a bare https://amazonaws.com endpoint and
        identify themselves only via the ?Version= date string. This method
        maps those dates to IAM service prefixes using AWS_VERSION_TO_SERVICE.

        Args:
            endpoint: Full endpoint URL string.

        Returns:
            IAM service prefix string, or None if Version= is absent or unknown.
        """
        params = urllib.parse.parse_qs(urllib.parse.urlparse(endpoint).query)
        version = params.get('Version', [None])[0]
        return self.AWS_VERSION_TO_SERVICE.get(version)

    def _aws_rest_permission(self, service, path, method, endpoint):
        """Return a permission for REST-style AWS APIs that have no Action param."""
        # Access Analyzer (REST-based, not query-action)
        if service == 'access-analyzer':
            if re.search(r'/analyzer/?$', path) or re.search(r'/analyzer\?', endpoint):
                return 'access-analyzer:ListAnalyzers'
            if re.search(r'/analyzer/[^/]+$', path):
                return 'access-analyzer:GetAnalyzer'

        if service == 'lambda':
            if re.search(r'/functions/?$', path):
                return 'lambda:ListFunctions'
            if re.search(r'/tags/', path):
                return 'lambda:ListTags'
            if re.search(r'/functions/[^/]+/versions', path):
                return 'lambda:ListVersionsByFunction'
            if re.search(r'/provisioned-concurrency', path):
                return 'lambda:GetProvisionedConcurrencyConfig'
            # Single function operations: /functions/{name} or /functions/{placeholder}
            if re.search(r'/functions/[^/?]+/?$', path):
                if method == 'DELETE':
                    return 'lambda:DeleteFunction'
                return 'lambda:GetFunction'

        # EKS
        if service == 'eks':
            if re.search(r'/clusters/[^/]+/node-groups/[^/]+', path):
                return 'eks:DescribeNodegroup'
            if re.search(r'/clusters/[^/]+/node-groups', path):
                return 'eks:ListNodegroups'
            if re.search(r'/clusters/[^/]+', path):
                return 'eks:DescribeCluster'
            if re.search(r'/clusters/?$', path):
                return 'eks:ListClusters'

        # S3
        if service == 's3':
            qs = urllib.parse.urlparse(endpoint).query
            qs_keys = set(urllib.parse.parse_qs(qs).keys()) | set(k.rstrip('=') for k in qs.split('&') if k)
            # Virtual-hosted-style addressing (e.g. "{bucket}.s3.amazonaws.com") already
            # encodes the bucket name in the host, unlike path-style addressing
            # (e.g. "s3.amazonaws.com/{bucket}/{key}"). In virtual-hosted style, the path
            # segment count can't be used to distinguish bucket-level vs. object-level
            # operations -- any non-empty path is an object key, even a single segment
            # (e.g. GET {bucket}.s3.amazonaws.com/report.csv is GetObject, not ListBucket).
            _host = urllib.parse.urlparse(endpoint).netloc.lower()
            is_virtual_hosted = '.s3.' in _host and not _host.startswith('s3.') and not _host.startswith('s3-')
            if 'location' in qs_keys or qs.startswith('location'):
                return 's3:GetBucketLocation'
            if 'logging' in qs_keys:
                return 's3:PutBucketLogging' if method == 'PUT' else 's3:GetBucketLogging'
            if 'acl' in qs_keys:
                return 's3:PutBucketAcl' if method == 'PUT' else 's3:GetBucketAcl'
            if 'policy' in qs_keys:
                return 's3:DeleteBucketPolicy' if method == 'DELETE' else 's3:GetBucketPolicy'
            if 'encryption' in qs_keys:
                return 's3:PutEncryptionConfiguration' if method == 'PUT' else 's3:GetEncryptionConfiguration'
            if 'tagging' in qs_keys:
                return 's3:PutBucketTagging' if method == 'PUT' else 's3:GetBucketTagging'
            if 'versioning' in qs_keys:
                return 's3:GetBucketVersioning'
            if 'publicAccessBlock' in qs_keys:
                return 's3:GetBucketPublicAccessBlock'
            if 'intelligent-tiering' in qs_keys:
                return 's3:GetIntelligentTieringConfiguration'
            if 'lifecycle' in qs_keys:
                return 's3:GetLifecycleConfiguration'
            if 'uploadId' in qs_keys:
                return 's3:ListMultipartUploadParts' if method == 'GET' else 's3:AbortMultipartUpload'
            if 'uploads' in qs_keys:
                return 's3:ListBucketMultipartUploads'
            # Root list
            if not is_virtual_hosted and (path in ('/', '') or not path.strip('/')):
                return 's3:ListAllMyBuckets'
            if is_virtual_hosted:
                # Any non-root path is an object key under the bucket named in the host.
                if path in ('/', '') or not path.strip('/'):
                    # No object key -- this is a bucket-level request (e.g. GET / on
                    # {bucket}.s3.amazonaws.com lists bucket contents).
                    if method in ('GET', 'HEAD'):
                        return 's3:ListBucket'
                    if method == 'PUT':
                        return 's3:CreateBucket'
                    if method == 'DELETE':
                        return 's3:DeleteBucket'
                else:
                    if method in ('GET', 'HEAD'):
                        return 's3:GetObject'
                    if method == 'PUT':
                        return 's3:PutObject'
                    if method == 'DELETE':
                        return 's3:DeleteObject'
            # Distinguish bucket-level (1 segment) from object-level (2+ segments)
            all_segs = [p for p in path.strip('/').split('/') if p]
            if len(all_segs) <= 1:
                # Bucket-level operations
                if method in ('GET', 'HEAD'):
                    return 's3:ListBucket'
                if method == 'PUT':
                    return 's3:CreateBucket'
                if method == 'DELETE':
                    return 's3:DeleteBucket'
            else:
                # Object-level operations
                if method in ('GET', 'HEAD'):
                    return 's3:GetObject'
                if method == 'PUT':
                    return 's3:PutObject'
                if method == 'DELETE':
                    return 's3:DeleteObject'

        # CloudWatch
        if service == 'cloudwatch':
            return 'cloudwatch:GetMetricData' if method == 'POST' else 'cloudwatch:ListMetrics'

        return None

    def _aws_permission(self, endpoint, method, request_info, operation):
        """Determine the IAM permission string for an AWS API call.

        Resolution order:
        1. X-Amz-Target header service mapping (e.g. AWSPriceListService)
        2. S3-specific query-string key detection (when host is ambiguous)
        3. Query-string Action param (for query-action style services only)
        4. X-Amz-Target header on the resolved service (JSON services)
        5. PascalCase last path segment (e.g. /DescribeSavingsPlans)
        6. REST API lookup via _aws_rest_permission
        7. Operation name fallback

        Args:
            endpoint: Full endpoint URL string.
            method: HTTP method (GET, POST, etc.).
            request_info: Dict with host, headers, query_params, etc.
            operation: Human-readable operation name (fallback source).

        Returns:
            IAM permission string (e.g. "ec2:DescribeInstances"), or None.
        """
        host = request_info.get('host', '') if request_info else ''
        service = self._aws_service_from_host(host)
        # For bare amazonaws.com, try to infer service from Version= param
        if service == '__bare__':
            service = self._aws_infer_service_from_version(endpoint)
        # When host is dynamic, try to identify service from X-Amz-Target header.
        # e.g. AWSPriceListService.GetProducts -> pricing:GetProducts
        if not service and request_info and request_info.get('headers'):
            for _k, _v in request_info['headers'].items():
                if _k.lower() == 'x-amz-target' and '.' in _v:
                    _mapped = self.AWS_TARGET_HEADER_SERVICE_MAP.get(_v.split('.')[0])
                    if _mapped:
                        return f"{_mapped}:{_v.split('.')[-1]}"

        # When service cannot be determined from host or headers, fall back to detecting
        # S3 from the presence of S3-specific query-string keys in the endpoint URL.
        if not service:
            _qs = urllib.parse.urlparse(endpoint).query
            _qs_keys = (set(urllib.parse.parse_qs(_qs).keys()) |
                        set(k.rstrip('=') for k in _qs.split('&') if k))
            if _qs_keys & self.S3_OPERATION_QUERY_KEYS:
                service = 's3'

        if not service:
            return None

        parsed = urllib.parse.urlparse(endpoint)

        # 1. Query-string Action param — only for services that use the query-action API style
        params = urllib.parse.parse_qs(parsed.query)
        if 'Action' in params and service in self.AWS_QUERY_ACTION_SERVICES:
            return f"{service}:{params['Action'][0]}"

        # 2. X-Amz-Target header (JSON services like Organizations, CE)
        if request_info and request_info.get('headers'):
            for key, value in request_info['headers'].items():
                if key.lower() == 'x-amz-target' and '.' in value:
                    return f"{service}:{value.split('.')[-1]}"

        # 3. Path-based PascalCase action  (e.g., /DescribeSavingsPlans)
        path_parts = [p for p in parsed.path.split('/') if p and not p.startswith('{')]
        last = path_parts[-1] if path_parts else ''
        if re.match(r'^[A-Z][a-zA-Z]+$', last):
            return f"{service}:{last}"

        # 4. REST API lookup (before operation fallback to avoid false matches)
        rest = self._aws_rest_permission(service, parsed.path, method, endpoint)
        if rest:
            return rest

        # 5. Operation name fallback
        clean_op = operation.replace(' ', '') if operation else ''
        if re.match(r'^[A-Z][a-zA-Z]+$', clean_op):
            return f"{service}:{clean_op}"

        return None

    # ===== PERMISSION RESOLUTION — AZURE =====

    def _azure_permission(self, endpoint, method, request_info, operation):
        """Determine the ARM permission for an Azure API call."""

        def _verb(m):
            m = m.upper()
            if m == 'GET':
                return 'read'
            if m in ('PUT', 'PATCH'):
                return 'write'
            if m == 'DELETE':
                return 'delete'
            return 'action'

        # Blob / Queue / Table data-plane
        if '.blob.core.windows.net' in endpoint:
            parsed_q = urllib.parse.urlparse(endpoint).query
            qs = urllib.parse.parse_qs(parsed_q)
            comp = qs.get('comp', [''])[0].lower()
            if comp == 'list':
                restype = qs.get('restype', [''])[0].lower()
                if restype == 'container':
                    # List blobs within a container; ARM permission applies
                    return 'Microsoft.Storage/storageAccounts/blobServices/containers/blobs/read'
                # Root-level container listing
                return 'Microsoft.Storage/storageAccounts/blobServices/containers/list'
            if method.upper() == 'DELETE':
                return 'Microsoft.Storage/storageAccounts/blobServices/containers/blobs/delete'
            if method.upper() in ('PUT', 'PATCH'):
                return 'Microsoft.Storage/storageAccounts/blobServices/containers/blobs/write'
            # Other blob data-plane calls (e.g. ?restype=service&comp=properties) — RBAC, not ARM
            return None

        if '.queue.core.windows.net' in endpoint:
            # Queue data-plane — requires Storage Queue Data Reader RBAC role, not an ARM permission
            return None

        if '.table.core.windows.net' in endpoint:
            # Table data-plane — requires Storage Table Data Reader RBAC role, not an ARM permission
            return None

        # Pricing API — no ARM permission
        if 'prices.azure.com' in endpoint:
            return None

        parsed = urllib.parse.urlparse(endpoint)
        path = parsed.path

        # Azure Monitor batch metrics
        if 'metrics:getBatch' in endpoint or path.endswith('metrics:getBatch'):
            return 'Microsoft.Insights/metrics/read'

        # Blob tier change: PUT /{id}?comp=tier
        parsed_qs = urllib.parse.parse_qs(parsed.query)
        if parsed_qs.get('comp', [''])[0].lower() == 'tier':
            return 'Microsoft.Storage/storageAccounts/blobServices/containers/blobs/write'

        # Storage management policy (path has no {id} prefix — script lost container context)
        if re.search(r'/managementPolicies/default', path, re.IGNORECASE):
            return 'Microsoft.Storage/storageAccounts/managementPolicies/' + _verb(method)

        # Special top-level ARM paths without /providers/
        path_lower = path.lower()

        if re.match(r'^/subscriptions/?$', path_lower) or re.match(r'^/subscriptions/\{[^}]+\}/?$', path_lower):
            return 'Microsoft.Resources/subscriptions/read'

        if re.search(r'/subscriptions/[^/]+/resourcegroups/?$', path_lower):
            return 'Microsoft.Resources/subscriptions/resourceGroups/read'

        if 'savingsplanorder' in path_lower:
            if 'savingsplan' in path_lower and re.search(r'savingsplanorder[^/]*/savingsplan', path_lower):
                return 'Microsoft.BillingBenefits/savingsPlanOrders/savingsPlans/read'
            return 'Microsoft.BillingBenefits/savingsPlanOrders/read'

        if 'savingsPlan' in path or 'savingsplan' in path_lower:
            return 'Microsoft.BillingBenefits/savingsPlanOrders/savingsPlans/read'

        if 'microsoft.insights/metrics' in path_lower or ('/metrics' in path_lower and 'monitor' in endpoint.lower()):
            return 'Microsoft.Insights/metrics/read'

        # Activity Log events: 'management' is a fixed path segment, not an instance name
        if re.search(r'/providers/microsoft\.insights/eventtypes/management/values', path, re.IGNORECASE):
            return 'Microsoft.Insights/eventtypes/management/values/read'

        # ARM management.azure.com calls
        # Use the LAST /providers/ segment — Azure extension resources are always governed by the
        # innermost (child) provider namespace, not the parent. Requiring a dot in the namespace
        # prevents plain path words (e.g. the literal "providers") from matching as a namespace.
        _provider_matches = list(re.finditer(r'/providers/([A-Za-z][^/?]*\.[^/?]+)/([^/?]+)', path, re.IGNORECASE))
        m = _provider_matches[-1] if _provider_matches else None
        if m:
            # Normalize provider namespace to PascalCase — ARM RBAC permissions require it
            # e.g. "microsoft.operationalinsights" → "Microsoft.Operationalinsights"
            namespace = '.'.join(seg[0].upper() + seg[1:] if seg else seg for seg in m.group(1).split('.'))
            resource_type = m.group(2)
            after_provider = path[m.end():]

            sub_match = re.match(r'/[^/]+/([^/?]+)', after_provider)
            if sub_match:
                sub = sub_match.group(1)
                if not sub.startswith('{') and not re.match(r'^[0-9a-f-]{32,}$', sub, re.I):
                    after_sub = after_provider[sub_match.end():]
                    sub2_match = re.match(r'/([^/]+)/([^/?]+)', after_sub)
                    if sub2_match:
                        sub2_name = sub2_match.group(1)
                        sub2_type = sub2_match.group(2)
                        if not sub2_type.startswith('{'):
                            return f"{namespace}/{resource_type}/{sub}/{sub2_type}/{_verb(method)}"
                    return f"{namespace}/{resource_type}/{sub}/{_verb(method)}"

            return f"{namespace}/{resource_type}/{_verb(method)}"

        # Sub-resource paths where {id} is the full ARM resource URI.
        # Try exact then prefix match against the class-level SUB_RESOURCE_MAP table.
        sub_path_match = re.match(r'^/\{[^}]+\}/(.+?)(?:\?.*)?$', path)
        if sub_path_match:
            sub_suffix = sub_path_match.group(1).rstrip('/')
            # Try exact match first, then prefix match
            if sub_suffix in self.SUB_RESOURCE_MAP:
                perm = self.SUB_RESOURCE_MAP[sub_suffix]
                # Adjust verb for non-GET calls
                if method.upper() != 'GET':
                    perm = perm.rsplit('/', 1)[0] + '/' + _verb(method)
                return perm
            # Try matching by first segment (e.g. 'configurations/tls_version' → 'configurations')
            # Only when sub_suffix is fully literal (no variable placeholders like {setting})
            first_seg = sub_suffix.split('/')[0]
            if '{' not in sub_suffix and first_seg + '/' in '\n'.join(self.SUB_RESOURCE_MAP.keys()) + '\n':
                for k, v in self.SUB_RESOURCE_MAP.items():
                    if k.startswith(first_seg + '/'):
                        perm = v
                        if method.upper() != 'GET':
                            perm = perm.rsplit('/', 1)[0] + '/' + _verb(method)
                        return perm

        # Data lake / blob-variant endpoints not already caught above
        if '.blob.' in endpoint:
            return 'Microsoft.Storage/storageAccounts/blobServices/containers/blobs/read'

        if re.search(r'/subscriptions/[^/]+/resources/?$', path_lower):
            return 'Microsoft.Resources/subscriptions/resources/read'

        if re.search(r'/tenants/?$', path_lower):
            return 'Microsoft.Resources/tenants/read'

        if re.search(r'/subscriptions/[^/]+/metrics:getBatch', path_lower):
            return 'Microsoft.Insights/metrics/read'

        return None

    # ===== PERMISSION RESOLUTION — GCP =====

    def _gcp_permission(self, endpoint, method, request_info, operation):
        """Determine the IAM permission for a GCP API call."""
        host = request_info.get('host', '') if request_info else ''
        # Normalise – strip port
        host_clean = host.split(':')[0].lower()
        service = self.GCP_HOST_SERVICE.get(host_clean)
        if not service:
            return None

        parsed = urllib.parse.urlparse(endpoint)
        path = parsed.path

        # Recommender — look up the literal recommender ID in the class-level unified table
        if service == 'recommender':
            rec_match = re.search(r'/recommenders/([^/{}]+)/recommendations', path)
            if rec_match:
                rec_id = rec_match.group(1)
                if rec_id in self.RECOMMENDER_TYPE_TO_PERMISSION:
                    return self.RECOMMENDER_TYPE_TO_PERMISSION[rec_id]
            # Dynamic recommender type — cannot determine specific permission
            return None

        # Cloud SQL
        if service == 'cloudsql':
            if re.search(r'/instances/?', path):
                return 'cloudsql.instances.list'
            return None

        # Vertex AI (aiplatform)
        if service == 'aiplatform':
            # /v1/projects/{project}/locations/{location}/endpoints[/{id}]
            if re.search(r'/locations/[^/]+/endpoints/[^/]+$', path):
                if method.upper() == 'DELETE':
                    return 'aiplatform.endpoints.delete'
                return 'aiplatform.endpoints.get'
            if re.search(r'/locations/[^/]+/endpoints/?$', path):
                return 'aiplatform.endpoints.list'
            # /v1/projects/{project}/locations
            if re.search(r'/projects/[^/]+/locations/?$', path):
                return 'aiplatform.locations.list'
            # A synthesized bare-placeholder path (e.g. "/v1/{id}") occurs when the CWF
            # href is built from a single field holding a full resource name (e.g.
            # $endpoint["resourceID"] = "projects/{p}/locations/{l}/endpoints/{id}").
            # The analyzer cannot expand this back into the full REST path, but the
            # resource type can still be inferred from the operation name/method.
            if re.search(r'^/v1/\{[^/}]+\}$', path):
                if method.upper() == 'DELETE':
                    return 'aiplatform.endpoints.delete'
                return 'aiplatform.endpoints.get'
            return None

        # Resource Manager
        if service == 'resourcemanager':
            if re.search(r'/projects:search', path):
                return 'resourcemanager.projects.search'
            if re.search(r'/projects/[^/]+$', path):
                return 'resourcemanager.projects.get'
            if re.search(r'/projects/?$', path) or re.search(r'/projects$', path):
                return 'resourcemanager.projects.list'
            return None

        # Cloud Billing
        if service == 'cloudbilling':
            if re.search(r'/billingAccounts/[^/]+/projects', path):
                return 'billing.resourceAssociations.list'
            if re.search(r'/billingAccounts/?$', path):
                return 'billing.accounts.list'
            if re.search(r'/billingAccounts/[^/]+$', path):
                return 'billing.accounts.get'
            return None

        # Logging
        if service == 'logging':
            if 'entries' in path:
                return 'logging.logEntries.list'
            return None

        # Monitoring
        if service == 'monitoring':
            if 'timeSeries' in path or 'timeseries' in path.lower():
                return 'monitoring.timeSeries.list'
            return None

        # Storage
        if service == 'storage':
            # JSON API style: /storage/v1/b/{bucket}[/o[/{object}]]
            if re.search(r'/b/[^/]+/iam', path):
                return 'storage.buckets.getIamPolicy'
            if re.search(r'/b/[^/]+/o/[^/]+', path):
                return 'storage.objects.get'
            if re.search(r'/b/[^/]+/o', path):
                return 'storage.objects.list'
            if re.search(r'/b/?$', path) or re.search(r'/b\?', endpoint):
                return 'storage.buckets.list'
            # XML/S3-compatible API style: storage.googleapis.com/{bucket}/{object}
            # (no "/storage/v1/b/" prefix). Used by CBI ingestion templates that pull a
            # single object directly by path rather than via the JSON API. A path with
            # 2+ segments here is an object key under the named bucket; a single segment
            # (or empty path) is a bucket-level request.
            if not path.startswith('/storage/'):
                segs = [p for p in path.strip('/').split('/') if p]
                if len(segs) >= 2:
                    m_upper = method.upper()
                    if m_upper in ('PUT', 'POST'):
                        return 'storage.objects.create'
                    if m_upper == 'DELETE':
                        return 'storage.objects.delete'
                    return 'storage.objects.get'
            m_upper = method.upper()
            if m_upper in ('PUT', 'PATCH'):
                return 'storage.buckets.update'
            if m_upper == 'DELETE':
                return 'storage.buckets.delete'
            if m_upper == 'POST':
                return 'storage.buckets.create'
            return 'storage.buckets.get'

        # BigQuery
        if service == 'bigquery':
            if re.search(r'/datasets/[^/]+/tables', path):
                return 'bigquery.tables.list'
            if re.search(r'/datasets', path):
                return 'bigquery.datasets.list'
            return None

        # Compute
        if service == 'compute':
            # Aggregated list: /compute/v1/projects/{id}/aggregated/{resource}
            # GCP IAM does not have a separate 'aggregatedList' permission; the IAM
            # permission for both the per-zone 'list' and cross-zone 'aggregatedList'
            # API calls is simply compute.{resource}.list.
            agg_match = re.search(r'/aggregated/([^/?]+)', path)
            if agg_match:
                resource = agg_match.group(1).rstrip('/')
                return f'compute.{resource}.list'

            # /compute/v1/projects/{id}/regions
            if re.search(r'/projects/[^/]+/regions/?$', path):
                return 'compute.regions.list'

            # /compute/v1/projects/{id}/zones  (list or single zone listing)
            if re.search(r'/projects/[^/]+/zones/?$', path):
                return 'compute.zones.list'

            # /compute/v1/projects/{id}/zones/{zone}/{resource}
            zone_match = re.search(r'/zones/[^/]+/([^/?]+)/?$', path)
            if zone_match:
                resource = zone_match.group(1)
                if not resource.startswith('{'):
                    return f'compute.{resource}.list'

            # /compute/v1/projects/{id}/regions/{region}/{resource}
            region_match = re.search(r'/regions/[^/]+/([^/?]+)/?$', path)
            if region_match:
                resource = region_match.group(1)
                if not resource.startswith('{'):
                    return f'compute.{resource}.list'

            # /compute/v1/projects/{id}/global/{resource}
            global_match = re.search(r'/global/([^/?]+)/?$', path)
            if global_match:
                resource = global_match.group(1)
                # Include variable resources as placeholders (e.g. compute.{type}.list)
                return f'compute.{resource}.list'

            return None

        # Kubernetes Engine (GKE) — container.googleapis.com
        # Path structure (v1 and v1beta1):
        #   /v1/projects/{id}/locations/{loc}/{resource}          → list
        #   /v1/projects/{id}/locations/{loc}/{resource}/{name}   → get/update/delete
        #   /v1/projects/{id}/zones/{zone}/{resource}             → list (legacy)
        #   /v1/projects/{id}/zones/{zone}/{resource}/{name}      → get (legacy)
        if service == 'container':
            method_upper = method.upper()
            path_parts = [p for p in path.rstrip('/').split('/') if p]
            if not path_parts:
                return None
            last = path_parts[-1]
            if last.startswith('{'):
                # Last segment is a resource ID — find the preceding resource type
                non_placeholder = [p for p in path_parts if not p.startswith('{')]
                if not non_placeholder:
                    return None
                resource = non_placeholder[-1]
                if method_upper == 'DELETE':
                    return f'container.{resource}.delete'
                if method_upper in ('PUT', 'PATCH', 'POST'):
                    return f'container.{resource}.update'
                return f'container.{resource}.get'
            else:
                # Last segment is the resource type name — it's a list or create
                resource = last
                if method_upper == 'POST':
                    return f'container.{resource}.create'
                return f'container.{resource}.list'



    def _format_operation_from_method(self, method, resource):
        """Format an operation name from HTTP method and resource type.

        Args:
            method: HTTP method (GET, POST, PUT, DELETE, PATCH)
            resource: Resource name from URL

        Returns:
            Formatted operation name
        """
        # Clean up resource name - handle camelCase, snake_case, and kebab-case
        # Convert camelCase to spaces: virtualNetworkGateways -> virtual Network Gateways
        # (re is already imported at module level --- no local import needed)
        # Insert space before capital letters (except at start)
        resource = re.sub(r'([a-z])([A-Z])', r'\1 \2', resource)

        # Replace separators with spaces
        resource = resource.replace('-', ' ').replace('_', ' ')

        # Capitalize each word
        resource_words = resource.split()
        resource = ' '.join(word.capitalize() for word in resource_words)

        # Map method to operation prefix
        method = method.upper()
        if method == 'GET':
            # If plural (and not a known non-plural word ending in 's'), use List; otherwise Get
            if resource.endswith('s') and len(resource) > 1 and resource.lower() not in self.NON_PLURAL_WORDS:
                return f'List {resource}'
            else:
                return f'Get {resource}'
        elif method == 'POST':
            return f'Create {resource}'
        elif method == 'PUT':
            return f'Update {resource}'
        elif method == 'PATCH':
            return f'Update {resource}'
        elif method == 'DELETE':
            return f'Delete {resource}'
        else:
            return f'{method} {resource}'

    # ===== CWF BLOCK PARSING =====

    def _cwf_path_is_specific(self, host, path):
        """Return True only if the path identifies a specific cloud resource type.

        Used to avoid stopping a datasource trace at overly generic paths
        like /subscriptions or /v1/projects that don't reveal a resource type.
        """
        if not path:
            return False
        if 'googleapis.com' in host:
            return any(s in path for s in ['/compute/', '/sql/', '/storage/', '/bigtable/'])
        if 'azure.com' in host or 'management.azure' in host:
            return '/providers/' in path
        # For other hosts (AWS, etc.) any non-trivial path is specific
        return path not in ('/', '/subscriptions', '/subscriptions/')

    def _trace_datasource_api(self, ds_name, depth=0, visited=None):
        """Recursively trace a datasource chain to find its underlying API host and path.

        Returns (host, path) or (None, None).
        Top-level calls (depth==0) are memoized in self._trace_cache.
        """
        if visited is None:
            # Check memo cache for top-level calls only
            if ds_name in self._trace_cache:
                return self._trace_cache[ds_name]
            visited = set()
        if depth > 10 or ds_name in visited:
            return None, None
        visited.add(ds_name)

        pat = re.compile(
            r'datasource\s+"' + re.escape(ds_name) + r'"\s+do(.*?)^end',
            re.MULTILINE | re.DOTALL
        )
        m = pat.search(self.content)
        if not m:
            return None, None
        ds_body = m.group(1)

        # Check for a request block with explicit host (literal string or parameter variable)
        host_m = re.search(r'\bhost\s+"([^"]+)"', ds_body)
        if host_m:
            host = host_m.group(1)
        else:
            # Try host with a $param_ variable: host $param_azure_endpoint
            param_host_m = re.search(r'\bhost\s+\$+param_(\w+)', ds_body)
            if param_host_m:
                param_name = 'param_' + param_host_m.group(1)
                host = self._resolve_parameter_from_content(param_name)
            else:
                host = None

        if host:
            # path join([...])
            path_join_match = re.search(r'path\s+join\(\s*\[([^\]]+)\]\s*\)', ds_body)
            if path_join_match:
                path_join_str = re.sub(r'\[["\'][^"\']*["\']\]', '', path_join_match.group(1))
                # Also strip val(...) calls so their quoted arguments are not captured as path segments
                path_join_str = re.sub(r'\bval\s*\([^)]+\)', '', path_join_str)
                lits = re.findall(r'"([^"]+)"', path_join_str)
                path = '{id}'.join(lits)
                if self._cwf_path_is_specific(host, path):
                    return host, path
                # Pattern: join([val(iter_item, "id"), "/suffix"]) — literal suffix appended to
                # the iterate datasource's path. Detect a leading val(iter_item,...) + literal suffix.
                val_suffix = re.search(
                    r'val\s*\(\s*iter_item.*?\)\s*,\s*"(/[^"]*)"', path_join_match.group(1)
                )
                if val_suffix:
                    suffix = val_suffix.group(1)
                    iter_ds = re.search(r'\biterate\s+\$(ds_\w+)', ds_body)
                    if iter_ds:
                        parent_h, parent_p = self._trace_datasource_api(
                            iter_ds.group(1), depth + 1, visited.copy()
                        )
                        if parent_h and parent_p and '/providers/' in (parent_p or ''):
                            combined = parent_p.rstrip('/') + '/{id}' + suffix
                            return parent_h, combined
            # literal path "..."
            path_literal_match = re.search(r'\bpath\s+"([^"]+)"', ds_body)
            if path_literal_match:
                path = path_literal_match.group(1)
                if self._cwf_path_is_specific(host, path):
                    return host, path
            # Host found but no specific path — fall through to trace dependencies

        # Trace all $ds_ references (run_script inputs and iterate)
        all_ds_refs = re.findall(r'\$(ds_\w+)', ds_body)
        seen_deps = visited.copy()
        for dep in all_ds_refs:
            h, p = self._trace_datasource_api(dep, depth + 1, seen_deps.copy())
            if h and self._cwf_path_is_specific(h, p or ''):
                return h, p

        # Return host with no path if we know the cloud provider but found no specific path
        if host:
            result = (host, None)
        else:
            result = (None, None)
        # Memoize top-level results (depth > 0 results depend on visited set so skip)
        if depth == 0:
            self._trace_cache[ds_name] = result
        return result

    def _build_cwf_define_context(self):
        """Build a mapping of define_name -> (api_host, arm_or_gcp_path).

        Resolves the 4-step escalation context chain used to associate a CWF
        define block with the cloud resource type it operates on:

        Step 1 - escalation_name -> [define_names]:
            Parse every escalation block to build a map from escalation name
            to the CWF defines it invokes via run "DEFINE".

        Step 2 - define_name -> datasource_name:
            Within each policy block, find validate_each $ds_X blocks that
            reference an escalation. That escalation's define names are
            associated with the datasource ds_X.

        Step 3 - datasource_name -> (host, path):
            Recursively trace each datasource via _trace_datasource_api to
            find the underlying API host and resource path.

        Step 4 - propagate context to nested helper defines:
            A top-level define may call inner helper defines (e.g.
            downsize_instances calling downsize_instance). Propagate the
            resolved context down to those callees so they also receive the
            correct host/path information.

        Returns:
            dict mapping define_name (str) -> (host: str, path: str or None).
        """
        content = self.content

        # Step 1: escalation_name -> [define_names it calls via run "..."]
        esc_to_defines = {}
        for esc_match in re.finditer(r'escalation\s+"(\w+)"\s+do(.*?)^end', content, re.MULTILINE | re.DOTALL):
            esc_name = esc_match.group(1)
            body = esc_match.group(2)
            defines = re.findall(r'run\s+"(\w+)"', body)
            if defines:
                esc_to_defines[esc_name] = defines

        # Step 2: define_name -> datasource_name (from validate_each blocks in policy blocks)
        define_to_ds = {}
        for pol_m in re.finditer(r'^policy\s+"[^"]+"\s+do(.*?)^end', content, re.MULTILINE | re.DOTALL):
            pol_body = pol_m.group(1)
            for ve_m in re.finditer(
                r'validate(?:_each)?\s+(\S+)\s+do(.*?)(?=^\s+(?:validate|end)\b)',
                pol_body, re.MULTILINE | re.DOTALL
            ):
                ds_ref = ve_m.group(1).lstrip('$')
                ve_body = ve_m.group(2)
                esc_refs = re.findall(r'escalate\s+\$(\w+)', ve_body)
                for esc_ref in esc_refs:
                    if esc_ref in esc_to_defines:
                        for define_name in esc_to_defines[esc_ref]:
                            if define_name not in define_to_ds:
                                define_to_ds[define_name] = ds_ref

        # Step 3: trace each datasource to find its API host and path
        define_context = {}
        for define_name, ds_name in define_to_ds.items():
            host, path = self._trace_datasource_api(ds_name)
            if host:
                define_context[define_name] = (host, path)

        # Step 4: propagate context from top-level defines to nested helper defines
        # (e.g. downsize_instances calls downsize_instance — propagate context to the callee)
        changed = True
        while changed:
            changed = False
            for caller_name, ctx in list(define_context.items()):
                define_pat = re.compile(
                    r'^define\s+' + re.escape(caller_name) + r'\b[^\n]*\bdo\b(.*?)^end',
                    re.MULTILINE | re.DOTALL
                )
                dm = define_pat.search(content)
                if not dm:
                    continue
                body = dm.group(1)

                # Build resourceType → callee mapping for if/elsif dispatch blocks:
                # if ($instance["resourceType"] == "X")
                #   call callee_name(...)
                rt_dispatch = {}  # {callee_name: resource_type_string}
                pending_rt = None
                for line in body.splitlines():
                    rt_match = re.search(r'\b(?:if|elsif)\b.*\["resourceType"\]\s*==\s*"([^"]+)"', line)
                    if rt_match:
                        pending_rt = rt_match.group(1)
                    call_match = re.search(r'\bcall\s+(\w+)\b', line)
                    if call_match:
                        if pending_rt:
                            rt_dispatch[call_match.group(1)] = pending_rt
                            pending_rt = None
                    # Reset pending_rt at end/else/end keywords
                    if re.match(r'\s*(end|else)\s*$', line):
                        pending_rt = None

                for callee in re.findall(r'\bcall\s+(\w+)', body):
                    if callee in define_context:
                        continue
                    if callee in rt_dispatch:
                        # Use the resource type from the if/elsif guard.
                        # Compound types like "Microsoft.Sql/servers/elasticPools" need
                        # intermediate /{id} segments: /providers/Microsoft.Sql/servers/{id}/elasticPools/{id}
                        rt = rt_dispatch[callee]
                        ctx_host = ctx[0] if ctx else 'management.azure.com'
                        rt_parts = rt.split('/')
                        ns = rt_parts[0]
                        sub_parts = []
                        for part in rt_parts[1:]:
                            sub_parts.append(part)
                            sub_parts.append('{id}')
                        arm_path = (
                            '/subscriptions/{id}/resourceGroups/{id}/providers/'
                            + ns + '/' + '/'.join(sub_parts)
                        )
                        define_context[callee] = (ctx_host, arm_path)
                    else:
                        define_context[callee] = ctx
                    changed = True

        return define_context

    # ===== GCP CWF PERMISSION HELPERS =====

    def _gcp_cwf_permission(self, resource_var, method, action_suffix, is_cloudsql=False, define_name=""):
        """Return the GCP IAM permission for a CWF http_* call.

        Args:
            resource_var: Variable name holding the resource (e.g. 'instance', 'disk', 'snapshot')
            method: HTTP method (GET, POST, PATCH, DELETE, PUT)
            action_suffix: Literal suffix appended to selfLink (e.g. '/stop', '/setMachineType', '')
            is_cloudsql: True if the resource is a Cloud SQL instance (sqladmin.googleapis.com)
        """
        action = action_suffix.lstrip('/')
        # Normalize variable name: try original then strip trailing 's' (instances→instance, disks→disk)
        # Try original first to avoid corrupting words like 'address' → 'addres'
        hint_orig = resource_var.lower()
        hint_stripped = hint_orig.rstrip('s')

        if is_cloudsql:
            if method == 'DELETE':
                return 'cloudsql.instances.delete'
            if action == 'setMachineType' or method in ('PATCH', 'PUT'):
                return 'cloudsql.instances.update'
            if method == 'GET':
                return 'cloudsql.instances.get'
            if method == 'POST':
                return 'cloudsql.instances.update'
            return None

        # Compute Engine permission lookup — use class-level table
        for hint in [hint_orig, hint_stripped]:
            perm = self.GCP_COMPUTE_CWF_PERMISSIONS.get(hint, {}).get(method, {}).get(action)
            if perm:
                return perm

        # Generic fallback: build a permission from the resource variable name.
        # Skip variable names so generic they don't identify a real GCP resource type.
        if hint_orig in self.GCP_GENERIC_VAR_NAMES or hint_stripped in self.GCP_GENERIC_VAR_NAMES:
            # When the resource variable is too generic, try to infer the resource type
            # from the define name (e.g. "label_bucket" → "bucket", "label_project" → "project").
            if define_name:
                for part in reversed(define_name.lower().split('_')):
                    if part in self.GCP_GENERIC_VAR_NAMES:
                        continue
                    perm = self.GCP_COMPUTE_CWF_PERMISSIONS.get(part, {}).get(method, {}).get(action)
                    if perm:
                        return perm
                    if part == 'project' and method in ('PATCH', 'PUT'):
                        return 'resourcemanager.projects.update'
                    break
            return None
        hint = hint_orig
        resource_plural = hint if hint.endswith('s') else hint + 's'
        if method == 'DELETE':
            return f'compute.{resource_plural}.delete'
        if method in ('PATCH', 'PUT'):
            return f'compute.{resource_plural}.update'
        if method == 'POST' and action:
            return f'compute.{resource_plural}.{action}'
        if method == 'GET':
            return f'compute.{resource_plural}.get'
        return None

    def _resolve_azure_cwf_href(self, href_expr, define_body, define_name, cwf_context):
        """Attempt to resolve an Azure CWF href expression to a full ARM path.

        For href: $href where $href = $instance["id"] + "/powerOff", returns
        the ARM collection path from the datasource context + "/{id}/powerOff".

        Resolution steps tried in order:
        1. Inline concatenation: $var["field"] + "/action" --- extract action suffix.
        2. Simple dict access: $var["field"] --- action suffix is empty.
        3. Backward variable lookup: find $varname = ... assignment in define body
           and parse its RHS for action suffix or type hints.
        4. ARM path from escalation context (cwf_context[define_name]).
        5. Synthesis from ACTION_TO_ARM_TYPE or VAR_HINT_TO_ARM_TYPE when context is
           missing or lacks a /providers/ segment.

        Args:
            href_expr: Raw href expression string from the CWF call body.
            define_body: Full text of the containing define block.
            define_name: Name of the containing define (for context lookup).
            cwf_context: dict from _build_cwf_define_context.

        Returns:
            ARM path string, or None if the path cannot be resolved.
        """
        action_suffix = ''
        _base_var_hint = ''
        href_expr = href_expr.strip().rstrip(',').strip()
        inline_concat_match = re.match(
            r'\$(\w+)\[["\'][\w]+["\']\]\s*\+\s*"(/[^"]*)"', href_expr
        )
        if not inline_concat_match:
            inline_concat_match = re.match(r"\$(\w+)\['[\w]+'\]\s*\+\s*'(/[^']*)'", href_expr)
        if inline_concat_match:
            action_suffix = inline_concat_match.group(2)
        else:
            # Simple dict access: $instance["id"] with no suffix
            simple_field_match = re.match(r'\$(\w+)\[["\'][\w]+["\']\]$', href_expr.rstrip())
            if not simple_field_match:
                simple_field_match = re.match(r"\$(\w+)\['[\w]+'\]$", href_expr.rstrip())
            if simple_field_match:
                action_suffix = ''
            else:
                # --- Case 2: href is a simple variable $href — look backward for assignment
                var_name = href_expr.lstrip('$').split('[')[0].split("'")[0]
                # Find ALL assignments of this variable; use the last meaningful one
                all_assignments = re.findall(
                    r'\$' + re.escape(var_name) + r'\s*=\s*(.+)',
                    define_body
                )
                if not all_assignments:
                    # href is a function parameter with no body assignment.
                    # Check variable name for resource type hints before falling back to context.
                    # e.g. $snapshotId → snapshots, $snapshotName → snapshots
                    var_lower = var_name.lower()
                    for hint_str, arm_type in self.AZURE_VAR_NAME_TO_ARM.items():
                        if var_lower.startswith(hint_str):
                            return (
                                '/subscriptions/{id}/resourceGroups/{id}/providers/'
                                + arm_type + '/{id}'
                            )
                    # Fall back to using the context's ARM path directly
                    context = cwf_context.get(define_name)
                    if context:
                        _, arm_path = context
                        if arm_path and '/providers/' in arm_path:
                            return arm_path.rstrip('/') + '/{id}'
                    return None

                # Check all RHS values; prefer join( patterns for synthesizing ARM paths
                join_rhs = next((r for r in all_assignments if 'join(' in r), None)
                rhs = (join_rhs or all_assignments[-1]).strip()

                # Parse assignment: $param["field"] + "/action" or just $param["field"]
                rhs_action_match = re.match(r'\$\w+\[["\'][\w]+["\']\]\s*\+\s*"(/[^"]*)"', rhs)
                if not rhs_action_match:
                    rhs_action_match = re.match(r"\$\w+\['[\w]+'\]\s*\+\s*'(/[^']*)'", rhs)
                if rhs_action_match:
                    action_suffix = rhs_action_match.group(1)
                elif re.match(r'\$\w+\[["\'][\w]+["\']\]', rhs):
                    # Check if the field name hints at a different resource type than context.
                    # e.g. $item['attached_vm'] → virtualMachines, $item['disk_id'] → disks
                    field_match = re.match(r"\$\w+\[['\"]([\w]+)['\"]\]", rhs)
                    if field_match:
                        field_name = field_match.group(1).lower()
                        for hint_key, arm_type in self.AZURE_FIELD_TYPE_MAP.items():
                            if hint_key in field_name:
                                sub_id = (
                                    '/subscriptions/{id}/resourceGroups/{id}/providers/'
                                    f'Microsoft.Compute/{arm_type}' + '/{id}'
                                )
                                return sub_id
                    action_suffix = ''
                else:
                    # Handle join([..., "Microsoft.X", "/type/", ...]) patterns
                    if 'join(' in rhs or 'join([' in rhs:
                        # Extract all string literals from the join call
                        literals = re.findall(r'"(Microsoft\.[^"]+)"', define_body)
                        type_hints = re.findall(r'"(/[^"]+/)"', define_body)
                        if literals and type_hints:
                            ns = literals[0]  # e.g. "Microsoft.Compute"
                            type_part = type_hints[0].strip('/')  # e.g. "snapshots"
                            synthetic_path = (
                                '/subscriptions/{id}/resourceGroups/{id}/providers/'
                                + ns + '/' + type_part + '/{id}'
                            )
                            return synthetic_path
                    return None

                # Store a hint from the RHS base variable for fallback context synthesis below
                # e.g. $instance["resourceID"] → hint = "instance"
                base_var_m = re.match(r'\$(\w+)\[', rhs)
                _base_var_hint = base_var_m.group(1).lower() if base_var_m else ''

        # Look up the ARM path from the escalation context
        context = cwf_context.get(define_name)
        host, arm_path = context if context else (None, None)
        if not arm_path or '/providers/' not in arm_path:
            # Context is missing or invalid (e.g. wrong datasource traced for this define).
            # Try to synthesise the ARM path from:
            # 1. Action suffix (e.g. /start, /deallocate → virtualMachines)
            # 2. Variable-name hint (e.g. $instance["resourceID"] → virtualMachines)
            synthetic_type = (
                self.ACTION_TO_ARM_TYPE.get(action_suffix)
                or self.VAR_HINT_TO_ARM_TYPE.get(_base_var_hint)
            )
            if synthetic_type:
                return (
                    '/subscriptions/{id}/resourceGroups/{id}/providers/'
                    + synthetic_type + '/{id}' + action_suffix
                )
            return None

        # Strip any trailing slashes and build: arm_path + /{id} + action_suffix
        return arm_path.rstrip('/') + '/{id}' + action_suffix

    def _extract_define_blocks(self):
        """Extract all CWF define...do...end blocks from the policy template."""
        if self._define_blocks_cache is not None:
            return self._define_blocks_cache
        define_blocks = []
        lines = self.content.split('\n')
        i = 0
        while i < len(lines):
            line = lines[i]
            # Match define header that starts with 'define name' and ends with 'do'
            define_match = re.match(r'^define\s+(\w+)', line)
            if define_match and re.search(r'\bdo\s*$', line):
                define_name = define_match.group(1)
                define_lines = []
                depth = 1  # header line opens with 'do'
                i += 1
                in_heredoc = False
                while i < len(lines) and depth > 0:
                    current_line = lines[i]
                    stripped = current_line.strip()
                    if in_heredoc:
                        if re.match(r'^EOS\s*$', stripped):
                            in_heredoc = False
                    elif not stripped.startswith('#'):
                        if re.search(r"<<-?'?EOS'?", stripped):
                            in_heredoc = True
                        # Each CWF block maps to exactly one 'end'.
                        # Count a line as ONE opener if it ends with 'do'
                        # (covers: foreach/while/sub/standalone do blocks).
                        # Count a line as ONE opener if it starts with 'if' or 'case'
                        # (these use end without a leading 'do').
                        # Never double-count (e.g. "foreach x do" is one opener, not two).
                        elif re.match(r'^end\s*$', stripped):
                            depth -= 1
                            if depth == 0:
                                break
                        elif re.search(r'\bdo\s*$', stripped):
                            depth += 1
                        elif re.match(r'\b(if|case)\b', stripped):
                            depth += 1
                    define_lines.append(current_line)
                    i += 1
                define_blocks.append({
                    'name': define_name,
                    'body': '\n'.join(define_lines)
                })
            i += 1
        self._define_blocks_cache = define_blocks
        return define_blocks

    # ===== FLEXERA PATH RESOLUTION =====
    # Flexera API requests are often built from hrefs or paths that are assembled at runtime
    # (join([...]) expressions, string concatenation, or values copied from an upstream
    # datasource). These helpers rebuild the path template so the call can be matched to a role.

    FLEXERA_HOST_NAMES = ('rs_optima_host', 'flexera_api_host', 'rs_governance_host')

    def _is_flexera_host(self, host):
        return (host or '').strip('{}') in self.FLEXERA_HOST_NAMES

    def _split_top_level(self, s, sep):
        """Split on a one-character separator, ignoring separators inside quotes or brackets."""
        parts, current, depth, quote = [], '', 0, None
        for ch in s:
            if quote:
                current += ch
                if ch == quote:
                    quote = None
            elif ch in ('"', "'"):
                quote = ch
                current += ch
            elif ch in '([{':
                depth += 1
                current += ch
            elif ch in ')]}':
                depth -= 1
                current += ch
            elif ch == sep and depth == 0:
                parts.append(current.strip())
                current = ''
            else:
                current += ch
        if current.strip():
            parts.append(current.strip())
        return parts

    def _path_piece(self, piece):
        """Convert one element of a path expression into a template fragment."""
        piece = piece.strip()
        quoted = re.match(r'^(["\'])(.*)\1$', piece, re.DOTALL)
        if quoted:
            return quoted.group(2)
        name = piece.lstrip('$')
        if name == 'rs_org_id':
            return '{org}'
        if name == 'rs_project_id':
            return '{project}'
        return '{id}'

    def _expr_to_path_template(self, expr):
        """Convert a join([...]) or "a" + b + "c" expression into a path template.

        Returns None when the expression has no string literal to anchor the path.
        """
        expr = expr.strip().rstrip(',')
        join_m = re.match(r'^join\(\s*\[(.*)\]\s*(?:,\s*(?:""|\'\'))?\s*\)$', expr, re.DOTALL)
        pieces = self._split_top_level(join_m.group(1), ',') if join_m else self._split_top_level(expr, '+')
        if not any(re.match(r'^["\']', p) for p in pieces):
            return None
        return self._join_path_pieces(pieces)

    def _join_path_pieces(self, pieces):
        """Concatenate path pieces; a runtime value is its own segment unless it follows a slash."""
        result = ''
        for piece in pieces:
            fragment = self._path_piece(piece)
            if fragment == '{id}' and result and not result.endswith('/'):
                fragment = '/{id}'
            result += fragment
        return result

    def _href_field_origins(self, field):
        """Find the Flexera path templates a datasource field named `field` can hold.

        Looks for `field "<field>", join([...])` declarations and for fields copied straight
        from the API response (`jmes_path(col_item, "<field>")`), in which case the origin is
        the item path under the datasource's own request path.
        """
        origins = []
        for m in re.finditer(r'\bfield\s+"%s"\s*,\s*(join\(\[[^\n]*\]\))' % re.escape(field), self.content):
            tmpl = self._expr_to_path_template(m.group(1))
            if tmpl and tmpl.startswith('/') and tmpl not in origins:
                origins.append(tmpl)
        for ds in self._extract_datasources():
            if not re.search(r'\bfield\s+"%s"\s*,\s*jmes_path\(col_item,\s*"%s"\)' % (re.escape(field), re.escape(field)), ds['body']):
                continue
            info = self._extract_request_info(ds['body'])
            if self._is_flexera_host(info.get('host')) and info.get('path', '').startswith('/'):
                tmpl = info['path'].rstrip('/') + '/{id}'
                tmpl = re.sub(r'/orgs/(?:\{dynamic\})?/', '/orgs/{org}/', tmpl)
                tmpl = re.sub(r'/projects/(?:\{dynamic\})?/', '/projects/{project}/', tmpl)
                if tmpl not in origins:
                    origins.append(tmpl)
        return origins

    def _resolve_flexera_cwf_paths(self, var_expr, define_body):
        """Resolve the href variable of a Flexera CWF http_request to candidate path templates.

        Handles `$href = $item["href"]`, `$href = $item["href"] + "/resolve"` and
        `$href = join([...])` assignments, tracing `$item["field"]` back to the datasource
        fields that populate it. Returns a list of candidate paths (possibly empty).
        """
        name = re.escape(var_expr.strip().lstrip('$'))
        assign = re.search(r'\$' + name + r'\s*=\s*([^\n]+)', define_body)
        if not assign:
            return []
        rhs = assign.group(1).strip()
        if rhs.startswith('join('):
            tmpl = self._expr_to_path_template(rhs)
            return [tmpl] if tmpl else []
        options = ['']
        for piece in self._split_top_level(rhs, '+'):
            field_m = re.match(r'^\$\w+\[\s*["\']([^"\']+)["\']\s*\]$', piece)
            if field_m:
                choices = self._href_field_origins(field_m.group(1)) or ['{id}']
            elif piece.startswith('join('):
                choices = [self._expr_to_path_template(piece) or '{id}']
            else:
                choices = [self._path_piece(piece)]
            options = [o + c for o in options for c in choices][:20]
        return [o for o in options if o.startswith('/')]

    def _prefer_role_matching_calls(self, methods, paths):
        """Pair every method with every candidate path, keeping only the pairs that match a
        Flexera role rule (or, failing that, an OpenAPI spec operation) when any do (otherwise just the first method and path)."""
        pairs = [(m, p) for m in methods for p in paths]
        matching = [
            (m, p) for m, p in pairs
            if any(m.upper() in ms and rx.search(p) for ms, rx, _role, _perms, _override in self.FLEXERA_ROLE_RULES)
        ] or [(m, p) for m, p in pairs if self._openapi_operation(m.upper(), p)]
        return matching or pairs[:1]

    def _resolve_iterate_field_from_script(self, datasource_body, field):
        """Resolve `val(iter_item, "<field>")` to the expression the iterated datasource's script
        assigns to `<field>`, rebuilt as a template (hosts resolve to the Flexera API host).
        """
        iter_m = re.search(r'\biterate\s+\$(ds_\w+)', datasource_body)
        if not iter_m:
            return None
        ds_m = re.search(r'datasource\s+"%s"\s+do\b(.+?)\nend\b' % re.escape(iter_m.group(1)), self.content, re.DOTALL)
        script_ref = re.search(r'run_script\s+\$(\w+)', ds_m.group(1)) if ds_m else None
        if not script_ref:
            return None
        script_m = re.search(r'script\s+"%s"[^\n]*\bdo\b(.+?)\nend\b' % re.escape(script_ref.group(1)), self.content, re.DOTALL)
        if not script_m:
            return None
        field_m = re.search(r'\b%s\s*:\s*([^\n]+?),?\s*\n' % re.escape(field), script_m.group(1))
        if not field_m:
            return None
        expr = field_m.group(1).strip().rstrip(',')
        if re.match(r'^\w*flexera_api_hosts\s*\[\s*["\']flexera["\']\s*\]$', expr):
            return 'flexera_api_host'
        return self._expr_to_path_template(expr)

    def _resolve_uri_field_from_iterate(self, datasource_body):
        """When path val(iter_item, 'uri') is used, try to find the URI pattern by
        looking at the generator script of the iterate datasource."""
        # Find the iterate datasource name
        iter_ds_m = re.search(r'\biterate\s+\$(ds_\w+)', datasource_body)
        if not iter_ds_m:
            return None
        iter_ds_name = iter_ds_m.group(1)
        # Find that datasource block in the policy content
        iter_ds_m2 = re.search(
            rf'datasource\s+"{re.escape(iter_ds_name)}"\s+do\b(.+?)\nend\b',
            self.content, re.DOTALL
        )
        if not iter_ds_m2:
            return None
        iter_ds_body = iter_ds_m2.group(1)
        # Find the run_script reference in that datasource
        script_ref_m = re.search(r'run_script\s+\$(\w+)', iter_ds_body)
        if not script_ref_m:
            return None
        script_name = script_ref_m.group(1)
        # Find that script block in the policy content
        script_m = re.search(
            rf'script\s+"{re.escape(script_name)}"[^\n]*\bdo\b(.+?)\nend\b',
            self.content, re.DOTALL
        )
        if not script_m:
            return None
        script_body = script_m.group(1)
        # Look for uri: "/path/..." patterns
        uri_m = re.search(r'["\']uri["\']\s*:\s*["\']([^"\']+)["\']', script_body)
        if not uri_m:
            uri_m = re.search(r'\buri\s*=\s*["\']([^"\']+)["\']', script_body)
        if uri_m:
            uri_val = uri_m.group(1)
            # Strip any protocol/host prefix if present
            parsed = urllib.parse.urlparse(uri_val)
            return parsed.path if parsed.scheme else uri_val

        # Fallback: handle URI values built by concatenation where a path suffix
        # comes from a script parameter (e.g. uri: '/prefix/' + var + endpoint).
        # This pattern occurs when a single shared URI-generation script is called
        # multiple times with different endpoint arguments (one per resource type).
        uri_concat_m = re.search(r'\buri\s*:\s*([^\n,]+)', script_body)
        if uri_concat_m:
            expr = uri_concat_m.group(1).strip()
            # Find all lowercase identifier tokens in the expression
            id_tokens = re.findall(r'\b([a-z_]\w*)\b', expr)
            params_decl_m = re.search(r'parameters\s+((?:["\'][^"\']+["\']\s*,?\s*)+)', script_body)
            if params_decl_m and id_tokens:
                param_names = re.findall(r'["\']([^"\']+)["\']', params_decl_m.group(1))
                # Find the last identifier in the expression that is a declared parameter;
                # in a URI like '/prefix/' + variable + endpoint, the path suffix
                # parameter is typically the last variable in the concatenation.
                path_param = next(
                    (tok for tok in reversed(id_tokens) if tok in param_names),
                    None
                )
                if path_param:
                    param_idx = param_names.index(path_param)
                    # Extract the arguments passed to run_script in the iterate datasource,
                    # skipping the leading script reference ($script_name,).
                    rs_args_m = re.search(r'run_script\s+\$\w+\s*,\s*(.+)', iter_ds_body)
                    if rs_args_m:
                        args = [a.strip() for a in rs_args_m.group(1).split(',')]
                        if param_idx < len(args):
                            literal_m = re.match(r'''['"](/[^'"]+)['"]''', args[param_idx])
                            if literal_m:
                                return literal_m.group(1)
        return None

    def _scan_compute_selflink_resource_types(self):
        """Scan template datasource result blocks for compute.googleapis.com datasources
        that expose a selfLink field. Returns a set of resource type keys
        (e.g. {'disk', 'instance', 'snapshot'}) for CWF action permission inference
        when the resource variable name is too generic to identify the type directly.
        """
        resource_types = set()
        ds_pattern = re.compile(r'datasource\s+"(?:\w+)"\s+do\b(.+?)\nend\b', re.DOTALL)
        for ds_match in ds_pattern.finditer(self.content):
            ds_body = ds_match.group(1)
            if 'compute.googleapis.com' not in ds_body:
                continue
            if 'selfLink' not in ds_body:
                continue
            # Get the path for this datasource
            if 'path val(iter_item' in ds_body:
                path = self._resolve_uri_field_from_iterate(ds_body)
            else:
                path_m = re.search(r'path\s+["\']([^"\']+)["\']', ds_body)
                path = path_m.group(1) if path_m else None
            if not path:
                continue
            # Extract resource type from last meaningful path segment
            seg_m = re.search(r'/(?:aggregated|global|zones/[^/]+|regions/[^/]+)/([^/?]+)/?$', path)
            if seg_m:
                resource_plural = seg_m.group(1)
                # Strip one trailing 's' to get singular form matching gcp_cwf_permissions.json keys
                resource = resource_plural[:-1] if resource_plural.endswith('s') else resource_plural
                resource_types.add(resource)
        return resource_types

    def _resolve_cwf_host(self, host_expr, define_body):
        """Resolve a CWF host expression to an actual hostname or placeholder.

        Tries the CWF_HOST_MAP first, then backwards variable lookup in the define block,
        then parameter resolution.  Also handles inline string-concatenation expressions
        like: "ec2." + $instance["region"] + ".amazonaws.com"
        """
        host_expr = host_expr.strip().rstrip(',')

        # Direct map lookup (handles $param_azure_endpoint, $$rs_optima_host, etc.)
        if host_expr in self.CWF_HOST_MAP:
            return self.CWF_HOST_MAP[host_expr]

        # Inline concatenation: expression contains "+" and quoted string parts
        # e.g.  "ec2." + $instance["region"] + ".amazonaws.com"
        # Strip dict-key accesses like ["region"] or ['region'] so they don't get picked up as strings.
        if '+' in host_expr:
            expr_stripped = re.sub(r'\[["\'][^"\']*["\']\]', '', host_expr)
            strings = re.findall(r'["\']([^"\']+)["\']', expr_stripped)
            if strings:
                full = ''.join(strings)
                if 'amazonaws.com' in full:
                    parts = []
                    for j, s in enumerate(strings):
                        parts.append(s)
                        if j < len(strings) - 1:
                            parts.append('{region}')
                    return ''.join(parts)
                else:
                    parts = []
                    for j, s in enumerate(strings):
                        parts.append(s)
                        if j < len(strings) - 1:
                            parts.append('{id}')
                    result = ''.join(parts)
                    # If the single string literal starts with '.', the variable before the '+' was stripped;
                    # prepend a placeholder so the hostname is valid.
                    if result.startswith('.'):
                        before_dot = re.search(r'(\w+)\s*\+', host_expr)
                        ph = self._get_semantic_placeholder(before_dot.group(1)) if before_dot else '{id}'
                        result = ph + result
                    return result

        # Backwards variable lookup: look for $varname = "..." + $var + "..." in define body
        var_name = re.sub(r'^\$+', '', host_expr)
        if var_name:
            assign_match = re.search(
                rf'\${re.escape(var_name)}\s*=\s*(.+)',
                define_body
            )
            if assign_match:
                rhs = assign_match.group(1).strip()
                # Fix 6: join([$iter_var["field"], ".service.com"]) pattern.
                # Seen in Okta template: $host = join([$user["org"], ".okta.com"])
                # → synthesize {field}.service.com so the service can be identified.
                join_suffix_m = re.match(
                    r'join\(\s*\[\s*\$\w+\["?(\w+)"?\]\s*,\s*"(\.[^"]+)"\s*\]\s*\)',
                    rhs
                )
                if join_suffix_m:
                    field_name = join_suffix_m.group(1)    # e.g. "org"
                    domain_suffix = join_suffix_m.group(2)  # e.g. ".okta.com"
                    return f'{{{field_name}}}{domain_suffix}'
                # If the RHS is a string concatenation (contains '+'), recurse on it first.
                # This handles patterns like "ec2." + $instance["region"] + ".amazonaws.com"
                if '+' in rhs:
                    resolved = self._resolve_cwf_host(rhs, define_body)
                    if resolved:
                        return resolved
                # If RHS is a pure dict/array field access with no string literals,
                # skip — the extracted key is not a hostname; let auth-fallback handle it.
                elif re.search(r'\$\w+\[', rhs):
                    # When the variable holds a bucket's host field (e.g. $bucket["host"]),
                    # it resolves to a path-style S3 host at runtime (e.g. "s3.amazonaws.com"
                    # or "s3-{region}.amazonaws.com"), with the bucket name appearing in the
                    # request path/href rather than the host. Do not synthesize a
                    # virtual-hosted-style "{bucket}.s3.amazonaws.com" host here -- that
                    # would misrepresent the actual host and break path-based S3 permission
                    # inference (e.g. bucket-level vs. object-level operations).
                    if re.search(r'\$(?:\w*bucket\w*)\["host"\]', rhs, re.IGNORECASE):
                        return 's3.amazonaws.com'
                    # Otherwise: RHS is a dict field access with no string literals ---
                    # no host can be derived here; fall through to parameter resolution
                else:
                    strings = re.findall(r'"([^"]+)"', rhs)
                    if strings:
                        full = ''.join(strings)
                        if 'amazonaws.com' in full:
                            # Build host with {region} placeholder between string literals
                            parts = []
                            for j, s in enumerate(strings):
                                parts.append(s)
                                if j < len(strings) - 1:
                                    parts.append('{region}')
                            return ''.join(parts)
                        # If the resolved string is in CWF_HOST_MAP, return the mapped value
                        resolved_str = strings[0] if len(strings) == 1 else None
                        if resolved_str and resolved_str in self.CWF_HOST_MAP:
                            return self.CWF_HOST_MAP[resolved_str]
                        else:
                            parts = []
                            for j, s in enumerate(strings):
                                parts.append(s)
                                if j < len(strings) - 1:
                                    parts.append('{id}')
                            return ''.join(parts)

        # Try resolving $param_xxx from parameter definitions
        param_match = re.match(r'^\$+param_(\w+)', host_expr)
        if param_match:
            param_name = 'param_' + param_match.group(1)
            resolved = self._resolve_parameter_from_content(param_name)
            if resolved:
                return resolved

        return None

    def _extract_cwf_calls(self):
        """Extract HTTP API calls from CWF define...do...end blocks.

        Handles both http_request(...) and GCP-style http_get/post/patch/put/delete(...) calls.
        For Azure, resolves dynamic href variables using escalation context.
        For GCP, determines permission from selfLink variable name and action suffix.
        """
        api_calls = []
        define_blocks = self._extract_define_blocks()

        # Pre-build context: define_name -> (api_host, arm_or_gcp_path)
        cwf_context = self._build_cwf_define_context()

        for define_block in define_blocks:
            define_name = define_block['name']
            define_body = define_block['body']

            pos = 0
            while pos < len(define_body):
                # Match http_request OR GCP helper functions
                http_match = re.search(
                    r'\b(http_(?:request|get|post|patch|put|delete))\s*\(',
                    define_body[pos:]
                )
                if not http_match:
                    break

                func_name = http_match.group(1)
                # Determine HTTP method from the helper function name (http_get → GET, etc.).
                # http_request uses an explicit verb: field instead (handled below).
                method_from_func = self.CWF_FUNC_TO_METHOD.get(func_name)

                start = pos + http_match.end()
                depth = 1
                call_end = start
                while call_end < len(define_body) and depth > 0:
                    c = define_body[call_end]
                    if c == '(':
                        depth += 1
                    elif c == ')':
                        depth -= 1
                    call_end += 1

                call_body = define_body[start:call_end - 1]
                pos = call_end

                # Parse verb (explicit verb: field takes precedence, else infer from func name)
                # Note: verb/auth parsing uses the raw call_body so that the method keyword
                # is found even when the request body is held in a separate dict variable.
                verb_match = re.search(r'\bverb:\s*"([^"]+)"', call_body, re.IGNORECASE)
                method = verb_match.group(1).upper() if verb_match else (method_from_func or 'GET')
                # verb: $var where the variable is assigned string literals (e.g. "post" or "put")
                methods = [method]
                verb_var_m = re.search(r'\bverb:\s*\$(\w+)\s*[,\n)]', call_body)
                if verb_var_m:
                    assigned = re.findall(r'\$' + re.escape(verb_var_m.group(1)) + r'\s*=\s*"([A-Za-z]+)"', define_body)
                    if assigned:
                        methods = list(dict.fromkeys(m.upper() for m in assigned))
                        method = methods[0]

                # Parse auth for cloud provider inference (also check the expanded body
                # when the request was built in a separate dict variable).
                auth_match = re.search(r'\bauth:\s*(\$\$\w+)', call_body)
                auth_name = auth_match.group(1) if auth_match else None

                # ----------------------------------------------------------------
                # Pre-check: when the entire call argument is a single variable
                # (e.g. http_post($request)), the request dict was built earlier.
                # Resolve the variable to its dict literal so that url:/host: fields
                # can be extracted by the normal branches below.
                # Pattern:  $request = { "url": join(["https://", $host, "/path"]), ... }
                # ----------------------------------------------------------------
                expanded_call_body = call_body
                single_var_m = re.match(r'^\s*(\$\w+)\s*$', call_body)
                if single_var_m:
                    req_var_name = single_var_m.group(1).lstrip('$')
                    # Find the assignment start and extract a brace-balanced dict body.
                    assign_start_m = re.search(
                        r'\$' + re.escape(req_var_name) + r'\s*=\s*\{',
                        define_body
                    )
                    if assign_start_m:
                        # Walk forward tracking brace depth to find the matching '}'
                        start_pos = assign_start_m.end() - 1  # position of opening '{'
                        depth = 0
                        end_pos = start_pos
                        for i, ch in enumerate(define_body[start_pos:], start_pos):
                            if ch == '{':
                                depth += 1
                            elif ch == '}':
                                depth -= 1
                                if depth == 0:
                                    end_pos = i + 1
                                    break
                        expanded_call_body = define_body[start_pos:end_pos]
                        # Re-check auth from the expanded body if it wasn't in the call itself.
                        if not auth_name:
                            auth_m2 = re.search(r'"auth":\s*(\$\$\w+)', expanded_call_body)
                            auth_name = auth_m2.group(1) if auth_m2 else None

                # ----------------------------------------------------------------
                # Branch A — url: field present
                # GCP helper functions (http_get/post/etc.) and some Azure CWF calls
                # supply a single "url:" field containing either a selfLink variable
                # (GCP Compute Engine) or a full management.azure.com URL expression.
                # Also handles JSON-dict style "url": ... (from CWF $request = {...} dicts).
                # ----------------------------------------------------------------
                url_field_match = re.search(
                    r'"?url"?:\s*(.+?)(?=\s*,\s*\n|\s*\n)', expanded_call_body, re.MULTILINE
                )
                if url_field_match:
                    raw_url_expr = url_field_match.group(1).strip().rstrip(',')

                    # Resolve variable if needed
                    url_expr = raw_url_expr
                    if url_expr.startswith('$') and '[' not in url_expr and '+' not in url_expr:
                        var_name = url_expr.lstrip('$')
                        assign_m = re.search(
                            r'\$' + re.escape(var_name) + r'\s*=\s*(.+)',
                            define_body
                        )
                        if assign_m:
                            url_expr = assign_m.group(1).strip()

                    # ---- NEW: join(["https://", $host_var, "/path..."]) pattern ----
                    # Handles CWF defines that build a URL with join() and a host variable.
                    # We extract the host variable and the first path segment, then resolve
                    # the host variable via _resolve_cwf_host (param/CWF_HOST_MAP lookup).
                    join_url_m = re.match(
                        r'join\(\s*\[\s*"https://"\s*,\s*(\$\w+)\s*,\s*"(/[^"]*)"',
                        url_expr
                    )
                    if join_url_m:
                        cwf_host_var = join_url_m.group(1)
                        path_start = join_url_m.group(2)
                        resolved_host = self._resolve_cwf_host(cwf_host_var, define_body)
                        if resolved_host:
                            full_path = path_start + '/{id}'
                            if self._is_flexera_host(resolved_host):
                                join_pieces = self._split_top_level(
                                    re.match(r'join\(\s*\[(.*)\]\s*(?:,\s*(?:""|\'\'))?\s*\)$', url_expr, re.DOTALL).group(1), ',')
                                full_path = self._join_path_pieces(join_pieces[2:]) or full_path
                            request_info = {
                                'host': resolved_host,
                                'path': full_path,
                                'method': method,
                                'query_params': {}, 'body_params': {}, 'headers': {},
                            }
                            endpoint = self._build_endpoint_url(request_info)
                            if endpoint:
                                api_service = self._determine_api_service(resolved_host, path_start)
                                operation = self._extract_operation_name(endpoint, method, api_service, request_info)
                                permission = self._determine_api_permission(endpoint, method, api_service, request_info, operation)
                                api_calls.append({
                                    'policy_name': self.policy_name,
                                    'datasource_name': 'define_' + define_name,
                                    'method': method, 'endpoint': endpoint,
                                    'operation': operation, 'field': '{entire response}',
                                    'api_service': api_service, 'permission': permission,
                                })
                            continue

                    # Pattern: join([$var["selfLink"], "/action"]) — GCP CWF action via join()
                    # This is used when the action suffix must be appended to the selfLink URL,
                    # e.g. join([$resource["selfLink"], "/setLabels"]).
                    join_selflink_m = re.match(
                        r'join\s*\(\s*\[\s*\$(\w+)\s*\[\s*[\'"]selfLink[\'"]\s*\]\s*'
                        r',\s*[\'"]([^\'"]*)[\'"]',
                        url_expr
                    )
                    if join_selflink_m:
                        resource_var = join_selflink_m.group(1)
                        action_suffix = join_selflink_m.group(2)
                        is_cloudsql = bool(re.search(r'sqladmin\.googleapis\.com', self.content))
                        permission = self._gcp_cwf_permission(
                            resource_var, method, action_suffix, is_cloudsql, define_name
                        )
                        if permission:
                            ep_host = 'sqladmin.googleapis.com' if is_cloudsql else 'compute.googleapis.com'
                            ep_path = f'/compute/v1/projects/{{id}}/setLabels/{action_suffix.lstrip("/")}' if not is_cloudsql else f'/sql/v1beta4/projects/{{id}}/instances/{{id}}{action_suffix}'
                            endpoint = f'https://{ep_host}{ep_path}'
                            api_calls.append({
                                'policy_name': self.policy_name,
                                'datasource_name': 'define_' + define_name,
                                'method': method,
                                'endpoint': endpoint,
                                'operation': action_suffix.lstrip('/'),
                                'field': '{entire response}',
                                'api_service': 'GCP',
                                'permission': permission,
                            })
                        elif resource_var.lower() in self.GCP_GENERIC_VAR_NAMES:
                            # Generic resource variable with action suffix: scan template
                            # datasources for compute resources with selfLink to enumerate types.
                            action = action_suffix.lstrip('/')
                            for rt in self._scan_compute_selflink_resource_types():
                                perm = self.GCP_COMPUTE_CWF_PERMISSIONS.get(rt, {}).get(method, {}).get(action)
                                if perm:
                                    endpoint = f'https://compute.googleapis.com/compute/v1/projects/{{id}}/{rt}s/{{id}}/{action}'
                                    api_calls.append({
                                        'policy_name': self.policy_name,
                                        'datasource_name': 'define_' + define_name,
                                        'method': method,
                                        'endpoint': endpoint,
                                        'operation': action,
                                        'field': '{entire response}',
                                        'api_service': 'GCP',
                                        'permission': perm,
                                    })
                        continue

                    # Pattern: $var['selfLink'] or $var['selfLink'] + '/action'
                    self_link_match = re.match(
                        r"\$(\w+)\[[\'\"]selfLink[\'\"]\](?:\s*\+\s*['\"]([^'\"]*)['\"])?",
                        url_expr
                    )
                    if self_link_match:
                        resource_var = self_link_match.group(1)
                        action_suffix = self_link_match.group(2) or ''

                        # Determine if Cloud SQL by checking template datasources (not context,
                        # which may point to a wrong/unrelated datasource)
                        is_cloudsql = bool(re.search(r'sqladmin\.googleapis\.com', self.content))

                        permission = self._gcp_cwf_permission(
                            resource_var, method, action_suffix, is_cloudsql, define_name
                        )
                        if permission:
                            if is_cloudsql:
                                ep_host = 'sqladmin.googleapis.com'
                                ep_path = f'/sql/v1beta4/projects/{{id}}/instances/{{id}}{action_suffix}'
                            else:
                                ep_host = 'compute.googleapis.com'
                                r_lower = resource_var.lower()
                                if r_lower in self.GCP_GLOBAL_CWF_RESOURCES:
                                    ep_path = (
                                        f'/compute/v1/projects/{{id}}/global'
                                        f'/{resource_var}s/{{id}}{action_suffix}'
                                    )
                                elif r_lower in self.GCP_REGIONAL_CWF_RESOURCES:
                                    ep_path = (
                                        f'/compute/v1/projects/{{id}}/regions/{{id}}'
                                        f'/{resource_var}s/{{id}}{action_suffix}'
                                    )
                                else:
                                    ep_path = (
                                        f'/compute/v1/projects/{{id}}/zones/{{id}}'
                                        f'/{resource_var}s/{{id}}{action_suffix}'
                                    )
                            endpoint = f'https://{ep_host}{ep_path}'
                            api_calls.append({
                                'policy_name': self.policy_name,
                                'datasource_name': 'define_' + define_name,
                                'method': method,
                                'endpoint': endpoint,
                                'operation': action_suffix.lstrip('/') or resource_var,
                                'field': '{entire response}',
                                'api_service': 'GCP',
                                'permission': permission,
                            })
                        continue

                    # Pattern: full static URL string containing management.azure.com
                    azure_url_m = re.search(r'management\.azure\.com', url_expr)
                    if azure_url_m:
                        ctx = cwf_context.get(define_name)
                        if ctx:
                            _, arm_path = ctx
                            if arm_path and '/providers/' in arm_path:
                                full_path = arm_path.rstrip('/') + '/{id}'
                                host = 'management.azure.com'
                                request_info = {
                                    'host': host, 'path': full_path,
                                    'method': method, 'query_params': {},
                                    'body_params': {}, 'headers': {},
                                }
                                endpoint = self._build_endpoint_url(request_info)
                                if endpoint:
                                    api_service = 'Azure'
                                    operation = self._extract_operation_name(endpoint, method, api_service, request_info)
                                    permission = self._determine_api_permission(endpoint, method, api_service, request_info, operation)
                                    api_calls.append({
                                        'policy_name': self.policy_name,
                                        'datasource_name': 'define_' + define_name,
                                        'method': method, 'endpoint': endpoint,
                                        'operation': operation, 'field': '{entire response}',
                                        'api_service': api_service, 'permission': permission,
                                    })
                        continue

                    # Unrecognised url: pattern — skip.
                    # However, if the URL variable contains $param_azure_endpoint or
                    # $azure_endpoint, treat it as management.azure.com and derive from context.
                    if re.search(r'\$(?:param_)?azure_endpoint\b', url_expr):
                        ctx = cwf_context.get(define_name)
                        if ctx:
                            _, arm_path = ctx
                            if arm_path and '/providers/' in arm_path:
                                full_path = arm_path.rstrip('/') + '/{id}'
                                host = 'management.azure.com'
                                request_info = {
                                    'host': host, 'path': full_path,
                                    'method': method, 'query_params': {},
                                    'body_params': {}, 'headers': {},
                                }
                                endpoint = self._build_endpoint_url(request_info)
                                if endpoint:
                                    api_service = 'Azure'
                                    operation = self._extract_operation_name(endpoint, method, api_service, request_info)
                                    permission = self._determine_api_permission(endpoint, method, api_service, request_info, operation)
                                    api_calls.append({
                                        'policy_name': self.policy_name,
                                        'datasource_name': 'define_' + define_name,
                                        'method': method, 'endpoint': endpoint,
                                        'operation': operation, 'field': '{entire response}',
                                        'api_service': api_service, 'permission': permission,
                                    })
                    # Unrecognised url: pattern — log if verbose so coverage gaps are visible.
                    if self.verbose:
                        print(
                            f"  [CWF] {self.policy_name}: unrecognized url: pattern in "
                            f"define_{define_name}: {raw_url_expr!r}",
                            file=sys.stderr,
                        )
                    continue

                # ----------------------------------------------------------------
                # Branch B — host: + href:/path: fields
                # Standard http_request() calls supply host and path separately.
                # The host is resolved via _resolve_cwf_host (CWF_HOST_MAP lookup,
                # backwards variable assignment, or parameter resolution). The
                # path/href is either a literal string, a join([...]) array, or a
                # variable that may need Azure ARM context resolution.
                # ----------------------------------------------------------------
                host_match = re.search(r'\bhost:\s*(.+?)(?:\s*,\s*$|\s*\n)', expanded_call_body, re.MULTILINE)
                raw_host = host_match.group(1).strip().rstrip(',') if host_match else None

                host = None
                if raw_host:
                    host = self._resolve_cwf_host(raw_host, define_body)

                # Fallback: infer host from auth credential name
                if not host and auth_name:
                    auth_lower = auth_name.lower()
                    if 'azure' in auth_lower:
                        host = 'management.azure.com'
                    elif 'aws' in auth_lower:
                        host = 'amazonaws.com'
                    elif 'google' in auth_lower:
                        host = 'googleapis.com'
                    elif 'flexera' in auth_lower:
                        host = 'rs_optima_host'

                if not host:
                    continue
                if host == 'false' or host.startswith('false/'):
                    continue

                # Parse href or path
                path = None
                extra_paths = []
                href_match = re.search(r'\b(?:href|path):\s*"([^"]+)"', expanded_call_body)
                if href_match:
                    path = href_match.group(1)
                else:
                    join_match = re.search(r'\b(?:href|path):\s*join\(\[([^\]]+)\]\)', expanded_call_body)
                    if join_match:
                        strings = re.findall(r'"([^"]+)"', join_match.group(1))
                        path = '/{id}'.join(strings) if strings else '/{id}'
                        if self._is_flexera_host(host):
                            path = self._expr_to_path_template('join([' + join_match.group(1) + '])') or path
                    else:
                        var_match = re.search(r'\b(?:href|path):\s*(\$\S+)', expanded_call_body)
                        if var_match:
                            var_expr = var_match.group(1).rstrip(',')
                            # Try to resolve simple string variable ($href = "/")
                            vname = re.escape(var_expr.lstrip('$'))
                            lit_m = re.search(r'\$' + vname + r'\s*=\s*"([^"]*)"', define_body)
                            if lit_m:
                                # If the assignment is actually a concatenation (e.g. "/prefix/" + $var + "/suffix"),
                                # rebuild the path from the full RHS using string literals and placeholders.
                                concat_m = re.search(r'\$' + vname + r'\s*=\s*"[^"]*"\s*\+', define_body)
                                if concat_m:
                                    full_assign = re.search(r'\$' + vname + r'\s*=\s*([^\n]+)', define_body)
                                    if full_assign:
                                        rhs = full_assign.group(1).strip()
                                        path_parts = []
                                        for seg in re.split(r'\s*\+\s*', rhs):
                                            seg = seg.strip()
                                            # Segment like $item["id"] or $obj["fieldName"] — produce a placeholder, not the key name
                                            if re.match(r'^\$\w+\[', seg):
                                                field_m = re.search(r'\[["\']?(\w+)["\']?\]', seg)
                                                ph = self._get_semantic_placeholder(field_m.group(1)) if field_m else '{id}'
                                                path_parts.append(ph)
                                            else:
                                                str_m2 = re.search(r'"([^"]*)"', seg)
                                                if str_m2:
                                                    path_parts.append(str_m2.group(1))
                                                else:
                                                    var_m2 = re.search(r'\$(\w+)', seg)
                                                    ph = self._get_semantic_placeholder(var_m2.group(1)) if var_m2 else '{id}'
                                                    path_parts.append(ph)
                                        path = ''.join(path_parts) or '/{id}'
                                    else:
                                        path = (lit_m.group(1) or '') + '/{id}'
                                else:
                                    path = lit_m.group(1) or '/'
                            else:
                                # For Azure hosts, prefer the ARM-aware href resolver first — it
                                # correctly synthesizes full provider-qualified ARM paths (with the
                                # /subscriptions/{id}/resourceGroups/{id}/providers/ prefix) that the
                                # generic join([...]) builder below cannot produce, since it has no
                                # knowledge of ARM path structure. This matters for CWF defines that
                                # build hrefs via join(["Microsoft.X", "/type/", ...]) (e.g. snapshot
                                # creation), where the generic builder would otherwise emit a
                                # malformed path lacking a /providers/ segment, causing
                                # _azure_permission() to fail to resolve any permission at all.
                                _is_azure_host = 'azure' in (host or '').lower() or host == 'management.azure.com'
                                if _is_azure_host:
                                    resolved = self._resolve_azure_cwf_href(
                                        var_expr, define_body, define_name, cwf_context
                                    )
                                    if resolved:
                                        path = resolved
                                if not path and self._is_flexera_host(host):
                                    flexera_paths = self._resolve_flexera_cwf_paths(var_expr, define_body)
                                    if flexera_paths:
                                        path = flexera_paths[0]
                                        extra_paths = flexera_paths[1:]
                                if not path:
                                    # Check for join([...]) variable assignment:
                                    # $varname = join(["/prefix/", $var["field"], ...])
                                    # This pattern is used e.g. in Lambda CWF defines:
                                    # $href = join(["/2015-03-31/functions/", $function["resourceName"]])
                                    # Use a pattern that handles one level of nested brackets
                                    # (e.g. $var["key"] inside the join array).
                                    _join_m = re.search(
                                        r'\$' + vname + r'\s*=\s*join\(\[([^\[\]]*(?:\[[^\]]*\][^\[\]]*)*)\]\)',
                                        define_body
                                    )
                                    if _join_m:
                                        _join_content = _join_m.group(1)
                                        # Strip dict-key accessors so inner keys aren't captured as path segments
                                        _join_clean = re.sub(r'\[["\'][^"\']*["\']\]', '', _join_content)
                                        _join_strings = re.findall(r'"([^"]+)"', _join_clean)
                                        if _join_strings:
                                            path = '/{id}'.join(_join_strings)
                                            # If the cleaned join content ends with a variable (not a
                                            # quoted string), append a placeholder for it.
                                            # e.g. join(["/functions/", $fn["name"]]) → "/functions/{id}"
                                            _last_elem = _join_clean.rsplit(',', 1)[-1].strip()
                                            if _last_elem and not (_last_elem.startswith('"') or _last_elem.startswith("'")):
                                                path += '{id}' if path.endswith('/') else '/{id}'
                            if not path:
                                path = '/{id}'

                if not path:
                    path = '/'

                # Parse query_strings: { "key": "value", ... }
                # Values may be empty strings or variable references (e.g. $var["field"]).
                query_params = {}
                qs_match = re.search(r'query_strings:\s*\{([^}]+)\}', call_body, re.DOTALL)
                if qs_match:
                    qs_str = qs_match.group(1)
                    # Quoted key with quoted value (value may be empty)
                    for kv in re.finditer(r'"([^"]+)"\s*:\s*"([^"]*)"', qs_str):
                        query_params[kv.group(1)] = kv.group(2)
                    # Quoted key with non-quoted (variable) value — just record the key
                    for km in re.finditer(r'"([^"]+)"\s*:\s*\$\w', qs_str):
                        if km.group(1) not in query_params:
                            query_params[km.group(1)] = '{dynamic}'

                # Parse headers: { "key": "value", ... }
                # Supports both `headers:` (plural) and `header:` (singular) CWF keyword
                headers = {}
                h_match = re.search(r'\bheaders?:\s*\{([^}]+)\}', call_body, re.DOTALL)
                if h_match:
                    for kv in re.finditer(r'"([^"]+)"\s*:\s*"([^"]+)"', h_match.group(1)):
                        headers[kv.group(1)] = kv.group(2)

                # Parse query_strings: { ... } or query_strings: $var_name
                # If the value is a variable, trace the first assignment in the define body
                if not query_params:
                    qs_var_match = re.search(r'query_strings:\s*(\$\w+)', call_body)
                    if qs_var_match:
                        qvar = re.escape(qs_var_match.group(1).lstrip('$'))
                        qs_assign = re.search(
                            r'\$' + qvar + r'\s*=\s*\{([^}]+)\}',
                            define_body
                        )
                        if qs_assign:
                            for kv in re.finditer(r'"([^"]+)"\s*:\s*"([^"]+)"', qs_assign.group(1)):
                                query_params[kv.group(1)] = kv.group(2)

                candidate_calls = self._prefer_role_matching_calls(methods, [path] + extra_paths)
                for method, path in candidate_calls:
                    request_info = {
                        'host': host, 'path': path, 'method': method,
                        'query_params': query_params, 'body_params': {}, 'headers': headers,
                    }

                    endpoint = self._build_endpoint_url(request_info)
                    if not endpoint:
                        continue

                    api_service = self._determine_api_service(host, path)
                    operation = self._extract_operation_name(endpoint, method, api_service, request_info)
                    permission = self._determine_api_permission(endpoint, method, api_service, request_info, operation)

                    api_calls.append({
                        'policy_name': self.policy_name,
                        'datasource_name': 'define_' + define_name,
                        'method': method, 'endpoint': endpoint,
                        'operation': operation, 'field': '{entire response}',
                        'api_service': api_service, 'permission': permission,
                    })

        return api_calls

    # ===== MAIN EXTRACTION PIPELINE =====

    def extract_api_calls(self):
        """Extract all API calls from the policy template."""
        api_calls = []

        datasources = self._extract_datasources()

        for datasource in datasources:
            request_info = self._extract_request_info(datasource['body'])

            if not request_info['has_request']:
                continue

            # If request uses a script, extract info from the script
            if request_info['script_name']:
                script_request = self._extract_request_from_script(request_info['script_name'])
                if 'request do' not in datasource['body'] and not (script_request and script_request['path']):
                    # Pure data-transformation script: it builds no request, so it makes no API call
                    continue
                if script_request:
                    # Merge script request info
                    if script_request['host']:
                        request_info['host'] = script_request['host']
                    if script_request['path']:
                        request_info['path'] = script_request['path']
                    if script_request['method']:
                        request_info['method'] = script_request['method']
                    if script_request['query_params']:
                        request_info['query_params'].update(script_request['query_params'])
                    if script_request.get('body_params'):
                        request_info['body_params'] = script_request['body_params']
                    if script_request.get('headers'):
                        request_info['headers'].update(script_request['headers'])

            # Process all API calls (not just cloud providers)
            # When host is dynamic/unknown but an X-Amz-Target header is present (e.g. the AWS
            # Pricing API whose host comes from a runtime parameter), synthesize a bare
            # amazonaws.com host so the call is not silently skipped.
            if not request_info['host']:
                headers_lower = {k.lower(): v for k, v in request_info.get('headers', {}).items()}
                if 'x-amz-target' in headers_lower:
                    request_info = dict(request_info)
                    request_info['host'] = 'amazonaws.com'

            if request_info['host']:
                # Skip boolean-default parameters (false host means no URL configured)
                host_val = request_info['host']
                if host_val == 'false' or host_val.startswith('false/'):
                    continue

                # Determine which service this API call targets
                api_service = self._determine_api_service(request_info['host'], request_info.get('path'))

                # Extract fields from the response
                fields = self._extract_fields(datasource['body'])

                # Also extract fields from processing scripts (verbose only — near-useless in practice)
                if self.verbose:
                    processing_fields = self._extract_fields_from_processing_script(datasource['body'])
                    fields.extend(processing_fields)

                # Deduplicate fields while preserving order
                seen = set()
                unique_fields = []
                for field in fields:
                    if field not in seen:
                        unique_fields.append(field)
                        seen.add(field)

                # Build the endpoint URL
                endpoint = self._build_endpoint_url(request_info)

                # Extract operation name
                operation = self._extract_operation_name(endpoint, request_info['method'], api_service, request_info)
                permission = self._determine_api_permission(endpoint, request_info['method'], api_service, request_info, operation)

                if endpoint:
                    # If no fields found, add at least one entry for the API call
                    if not unique_fields:
                        api_calls.append({
                            'policy_name': self.policy_name,
                            'datasource_name': datasource['name'],
                            'method': request_info['method'],
                            'endpoint': endpoint,
                            'operation': operation,
                            'field': '{entire response}',
                            'api_service': api_service,
                            'permission': permission
                        })
                    else:
                        # Add one entry per field
                        for field in unique_fields:
                            api_calls.append({
                                'policy_name': self.policy_name,
                                'datasource_name': datasource['name'],
                                'method': request_info['method'],
                                'endpoint': endpoint,
                                'operation': operation,
                                'field': field,
                                'api_service': api_service,
                                'permission': permission
                            })

        # Also extract API calls from CWF define blocks (remediation/action calls)
        cwf_calls = self._extract_cwf_calls()
        api_calls.extend(cwf_calls)

        # Expand placeholder GCP permissions where resource type is a runtime variable.
        # Scans the template source for literal 'types = [...]' JS arrays and replaces
        # e.g. compute.{type}.list with compute.addresses.list, compute.disks.list, etc.
        api_calls = self._expand_dynamic_gcp_type_permissions(api_calls)

        # Add implicit companion GCP permissions that are always required alongside
        # a specific permission (e.g. compute.snapshots.create paired with createSnapshot).
        api_calls = self._add_gcp_implicit_paired_permissions(api_calls)

        # Add GCP Recommender API permissions extracted from recommender_map dicts and
        # inline type-suffix patterns in run_script calls.
        recommender_calls = self._extract_gcp_recommender_permissions()
        if recommender_calls:
            existing = {(c['policy_name'], c.get('permission')) for c in api_calls}
            for rc in recommender_calls:
                if (rc['policy_name'], rc['permission']) not in existing:
                    api_calls.append(rc)

        return api_calls

    def _extract_gcp_recommender_permissions(self):
        """Extract GCP Recommender API permissions from static patterns in the template.

        Handles two patterns:
        1. A JS `recommender_map = { "Label": "google.xxx.RecommenderType", ... }` dict —
           the full recommender type ID is a string literal value in the map.
        2. A path built as `"google.prefix." + type` where `type` suffix is passed as a
           string literal to run_script (e.g. "IdleResourceRecommender").

        Each extracted recommender type ID is looked up in a static table to produce the
        corresponding GCP IAM permission name.
        """
        found_type_ids = set()

        # Pattern 1: recommender_map = { "Label": "google.xxx.yyy.RecommenderType", ... }
        map_match = re.search(r'recommender_map\s*=\s*\{([^}]+)\}', self.content, re.DOTALL)
        if map_match:
            for kv in re.finditer(
                r'["\']([^"\']+)["\']\s*:\s*["\']([^"\']+)["\']', map_match.group(1)
            ):
                type_id = kv.group(2)
                if type_id.startswith('google.'):
                    found_type_ids.add(type_id)

        # Pattern 2: path built as "google.prefix." + type where type suffix is a string
        # literal passed to run_script (e.g. "IdleResourceRecommender"). Extract the
        # prefix from the path and all Recommender suffix literals from the template, then
        # combine. Invalid combinations are filtered out by the lookup table.
        for prefix_match in re.finditer(
            r'recommenders/(google\.[^"\']+)["\'][\s\S]*?\+\s*\w+', self.content
        ):
            prefix = prefix_match.group(1).rstrip('.')
            for suffix in re.findall(r'["\'](\w+Recommender)["\']', self.content):
                found_type_ids.add(f'{prefix}.{suffix}')

        result = []
        for type_id in sorted(found_type_ids):
            perm = self.RECOMMENDER_TYPE_TO_PERMISSION.get(type_id)
            if perm:
                result.append({
                    'policy_name': self.policy_name,
                    'datasource_name': 'recommender_' + type_id.split('.')[-1],
                    'method': 'GET',
                    'endpoint': (
                        'https://recommender.googleapis.com/v1/projects/{id}'
                        f'/locations/{{region}}/recommenders/{type_id}/recommendations'
                    ),
                    'operation': f'List {type_id.split(".")[-1]} Recommendations',
                    'field': '{entire response}',
                    'api_service': 'GCP',
                    'permission': perm,
                })
        return result

    def _add_gcp_implicit_paired_permissions(self, api_calls):
        """Add GCP permissions implicitly required alongside another permission.

        Some GCP operations require permissions on two different resources. The canonical
        example is disk snapshot creation: compute.disks.createSnapshot (on the source disk)
        always requires compute.snapshots.create (on the destination snapshot resource).
        These companion permissions cannot be derived from the API call alone, but they are
        a fixed GCP IAM invariant with no exceptions.
        """
        existing = {(c['policy_name'], c.get('permission')) for c in api_calls}

        additions = []
        for call in api_calls:
            perm = call.get('permission')
            if perm in self.IMPLICIT_PAIRS:
                for companion in self.IMPLICIT_PAIRS[perm]:
                    key = (call['policy_name'], companion)
                    if key not in existing:
                        new_call = dict(call)
                        new_call['permission'] = companion
                        new_call['datasource_name'] = call['datasource_name'] + '_implicit'
                        additions.append(new_call)
                        existing.add(key)

        return api_calls + additions

    def _expand_dynamic_gcp_type_permissions(self, api_calls):
        """
        Replace placeholder GCP compute permissions that contain a variable resource type
        (e.g. compute.{type}.list) with one entry per literal type found in the template source.

        GCP IAM uses compute.{resource}.list for both the per-zone 'list' API endpoint and
        the cross-zone 'aggregatedList' API endpoint, so both /aggregated/ and /global/ paths
        map to the same 'list' permission suffix.

        When multiple 'types = [...]' JS arrays exist (e.g. separate arrays for /global/
        and /aggregated/ paths), this method traces the chain:
          JS script (types) → generator datasource (run_script) → consumer datasource (iterate, path)
        to collect all relevant types into a single pool for expansion.
        Falls back to using all types when the chain cannot be traced.
        """
        placeholder_re = re.compile(r'^compute\.\{[^}]+\}\.list$')
        if not any(placeholder_re.match(c.get('permission') or '') for c in api_calls):
            return api_calls

        # --- Step 1: Collect type arrays per named JS script ---
        js_types = {}  # script_name -> [type, ...]
        for m in re.finditer(
            r'\bscript\s+"([^"]+)".*?^end\b',
            self.content, re.MULTILINE | re.DOTALL
        ):
            sname = m.group(1)
            body = m.group(0)
            types = []
            for raw in re.findall(r'\btypes\s*=\s*\[([^\]]+)\]', body, re.DOTALL):
                types.extend(re.findall(r'["\']([A-Za-z][A-Za-z0-9_]+)["\']', raw))
            if types:
                js_types[sname] = list(dict.fromkeys(types))

        if not js_types:
            return api_calls

        # --- Step 2: Map generator datasource → script name ---
        # Build a single combined regex to find any known script name reference in a datasource
        # body. This is O(datasources) rather than the naive O(datasources × scripts) double loop.
        gen_ds_map = {}  # ds_name -> script_name
        _any_script_pat = re.compile(
            r'\$(' + '|'.join(re.escape(sname) for sname in js_types) + r')\b'
        )
        for m in re.finditer(
            r'\bdatasource\s+"([^"]+)".*?^end\b',
            self.content, re.MULTILINE | re.DOTALL
        ):
            ds_name = m.group(1)
            body = m.group(0)
            sname_m = _any_script_pat.search(body)
            if sname_m:
                gen_ds_map[ds_name] = sname_m.group(1)

        # --- Step 3: Map types by tracing iterate → path ---
        # Both /aggregated/ and /global/ paths require compute.{resource}.list in GCP IAM,
        # so all types go into a single 'list' bucket regardless of the path pattern.
        suffix_types = {'list': []}
        for m in re.finditer(
            r'\bdatasource\s+"[^"]*".*?^end\b',
            self.content, re.MULTILINE | re.DOTALL
        ):
            body = m.group(0)
            iter_m = re.search(r'\biterate\s+\$(\w+)', body)
            if not iter_m or iter_m.group(1) not in gen_ds_map:
                continue
            sname = gen_ds_map[iter_m.group(1)]
            types = js_types[sname]
            # Identify whether this datasource uses an /aggregated/ or /global/ compute path
            path_src = ' '.join(re.findall(r'"(/compute/v1[^"]+)"', body))
            path_src += ' '.join(re.findall(r"'(/compute/v1[^']+)'", body))
            for join_args in re.findall(r'join\(\s*\[([^\]]+)\]', body):
                path_src += ''.join(re.findall(r'"([^"]+)"', join_args))
                path_src += ''.join(re.findall(r"'([^']+)'", join_args))
            if '/aggregated/' in path_src or '/global/' in path_src:
                suffix_types['list'].extend(types)

        for k in suffix_types:
            suffix_types[k] = list(dict.fromkeys(suffix_types[k]))

        # Fallback: if tracing failed, combine all types for all suffixes
        all_types = list(dict.fromkeys(
            [t for tl in js_types.values() for t in tl]
        ))

        expanded = []
        for call in api_calls:
            perm = call.get('permission') or ''
            m = placeholder_re.match(perm)
            if m:
                types = suffix_types.get('list') or all_types
                if not types:
                    expanded.append(call)
                    continue
                for resource_type in types:
                    expanded_call = dict(call)
                    expanded_call['permission'] = f'compute.{resource_type}.list'
                    expanded.append(expanded_call)
            else:
                expanded.append(call)
        return expanded


def main():
    """Main function to run the script."""
    parser = argparse.ArgumentParser(description='Extract REST API calls from Flexera Policy Templates.')
    parser.add_argument(
        '--output-dir',
        metavar='DIR',
        default=None,
        help='Write output files to DIR instead of the default data/policy_api_list/ directory.'
    )
    parser.add_argument(
        '--verbose', '-v',
        action='store_true',
        default=False,
        help='Print per-policy progress and warning details.'
    )
    parser.add_argument(
        '--openapi-spec',
        metavar='URL_OR_FILE',
        default=OPENAPI_SPEC_URL,
        help='Flexera OpenAPI spec used as the source of truth for Flexera API permissions '
             '(default: %(default)s).'
    )
    parser.add_argument(
        '--no-openapi',
        action='store_true',
        default=False,
        help='Do not load the OpenAPI spec; use only data/flexera_api_permissions.json.'
    )
    args = parser.parse_args()

    if not args.no_openapi:
        try:
            PolicyTemplateParser.FLEXERA_OPENAPI_OPS = load_flexera_openapi_operations(args.openapi_spec)
            annotated = sum(1 for op in PolicyTemplateParser.FLEXERA_OPENAPI_OPS if op['permissions'])
            print(f"Loaded {len(PolicyTemplateParser.FLEXERA_OPENAPI_OPS)} OpenAPI operations "
                  f"({annotated} with required permissions) from {args.openapi_spec}")
        except Exception as e:
            print(f"Warning: could not load the OpenAPI spec ({e}); using only "
                  f"data/flexera_api_permissions.json for Flexera API roles.", file=sys.stderr)

    # Get the repository root directory (two levels up from script location)
    repo_root = Path(__file__).resolve().parent.parent.parent

    # Path to active policy list
    active_policy_list_file = repo_root / 'data' / 'active_policy_list' / 'active_policy_list.json'

    if not active_policy_list_file.exists():
        print(f"Error: Active policy list not found: {active_policy_list_file}", file=sys.stderr)
        sys.exit(1)

    # Load active policy list
    with open(active_policy_list_file, 'r') as f:
        active_policies = json.load(f)

    policies = active_policies.get('policies', [])
    if not policies:
        print("Error: No policies found in active_policy_list.json", file=sys.stderr)
        sys.exit(1)

    print(f"Processing {len(policies)} policy templates...")

    # Collect all API calls
    all_api_calls = []
    processed_count = 0
    error_count = 0

    for policy_info in policies:
        policy_file = repo_root / policy_info['file_name']

        # Skip meta parent policies
        if '_meta_parent.pt' in str(policy_file):
            continue

        if not policy_file.exists():
            print(f"Warning: Policy file not found: {policy_file}", file=sys.stderr)
            error_count += 1
            continue

        try:
            # Parse the policy template
            pt_parser = PolicyTemplateParser(str(policy_file))
            pt_parser.verbose = args.verbose
            api_calls = pt_parser.extract_api_calls()

            # Add policy metadata to each API call
            for call in api_calls:
                call['policy_file'] = policy_info['file_name']
                call['policy_version'] = policy_info.get('version', '')

            all_api_calls.extend(api_calls)
            processed_count += 1

            if args.verbose:
                print(f"  [{processed_count}/{len(policies)}] {policy_info['file_name']}: {len(api_calls)} calls")
            elif processed_count % 50 == 0:
                print(f"  Processed {processed_count}/{len(policies)} policies...")

        except Exception as e:
            print(f"Error processing {policy_file}: {e}", file=sys.stderr)
            if args.verbose:
                import traceback
                traceback.print_exc(file=sys.stderr)
            error_count += 1

    # Deduplicate truly identical rows (same policy + datasource + method + endpoint +
    # operation + field + permission). This can happen when a datasource is reachable via
    # multiple CWF paths and gets processed more than once.
    _seen_keys = set()
    _deduped = []
    for _call in all_api_calls:
        _key = (
            _call.get('policy_file', ''),
            _call.get('datasource_name', ''),
            _call.get('method', ''),
            _call.get('endpoint', ''),
            _call.get('operation', ''),
            _call.get('field', ''),
            _call.get('permission', ''),
        )
        if _key not in _seen_keys:
            _seen_keys.add(_key)
            _deduped.append(_call)
    all_api_calls = _deduped

    for method, path, rule_perms, spec_perms in sorted(PolicyTemplateParser.FLEXERA_OPENAPI_CONFLICTS, key=str):
        print(f"Warning: OpenAPI spec and data/flexera_api_permissions.json disagree for {method} {path}: "
              f"spec requires {list(spec_perms)}, rules say {list(rule_perms) if isinstance(rule_perms, tuple) else rule_perms}. "
              f"The spec was used.", file=sys.stderr)

    for method, path, rule_perms, spec_perms in sorted(PolicyTemplateParser.FLEXERA_OPENAPI_OVERRIDES):
        print(f"Note: keeping data/flexera_api_permissions.json over the OpenAPI spec for {method} {path}: "
              f"rules say {list(rule_perms)}, spec requires {list(spec_perms)}.")

    print(f"\nProcessed {processed_count} policies successfully, {error_count} errors")
    print(f"Extracted {len(all_api_calls)} unique API call rows (after deduplication)")

    # Create output directory if it doesn't exist
    if args.output_dir:
        output_dir = Path(args.output_dir)
    else:
        output_dir = repo_root / 'data' / 'policy_api_list'
    output_dir.mkdir(parents=True, exist_ok=True)

    # Write to JSON
    json_output_file = output_dir / 'policy_api_list.json'
    with open(json_output_file, 'w') as f:
        json.dump({
            'api_calls': all_api_calls
        }, f, indent=2)

    print(f"JSON output written to: {json_output_file}")

    # Write to CSV
    csv_output_file = output_dir / 'policy_api_list.csv'
    with open(csv_output_file, 'w', newline='') as csvfile:
        writer = csv.DictWriter(csvfile, fieldnames=CSV_OUTPUT_FIELDS)

        writer.writeheader()
        for call in all_api_calls:
            writer.writerow(call)

    print(f"CSV output written to: {csv_output_file}")


if __name__ == '__main__':
    main()
