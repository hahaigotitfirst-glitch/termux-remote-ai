#!/usr/bin/env python3
"""Optional GitHub REST tools for Zmux. Uses only Python stdlib."""
import base64, json, os, re, urllib.error, urllib.parse, urllib.request
from pathlib import Path, PurePosixPath
API = "https://api.github.com"
TOKEN_PATH = Path.home() / ".config" / "zmux" / "github.token"
TIMEOUT, MAX_RESPONSE = 20, 1_000_000

def _token():
    value = os.environ.get("ZMUX_GITHUB_TOKEN", "").strip()
    if not value and TOKEN_PATH.is_file():
        if TOKEN_PATH.stat().st_mode & 0o077:
            raise RuntimeError(f"GitHub token file permissions are too open; run chmod 600 {TOKEN_PATH}")
        value = TOKEN_PATH.read_text(encoding="utf-8").strip()
    if not value: raise RuntimeError(f"GitHub is not configured. Store a fine-grained token at {TOKEN_PATH} (chmod 600), or set ZMUX_GITHUB_TOKEN.")
    return value

def _request(method, path, payload=None):
    # GitHub API methods are available to explicitly defined MCP tools.
    # Mutations remain gated by PHONE_MCP_GITHUB_READONLY in server.py.
    # Physical phone approval is optional and disabled by default.
    if method.upper() not in ("GET", "HEAD", "POST", "PUT", "PATCH", "DELETE"):
        raise RuntimeError("GitHub HTTP method is not permitted by this integration.")
    if not path.startswith("/") or ".." in path.split("/"): raise ValueError("Invalid GitHub API path")
    body = None if payload is None else json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(API + path, data=body, method=method, headers={
        "Accept":"application/vnd.github+json", "Authorization":"Bearer " + _token(),
        "X-GitHub-Api-Version":"2022-11-28", "User-Agent":"Zmux-GitHub-MCP/0.1",
        **({"Content-Type":"application/json"} if body is not None else {})})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as response:
            raw=response.read(MAX_RESPONSE+1)
            if len(raw)>MAX_RESPONSE: raise RuntimeError("GitHub response exceeded 1 MB safety limit")
            return json.loads(raw.decode("utf-8")) if raw else {}
    except urllib.error.HTTPError as exc:
        detail=exc.read(4096).decode("utf-8","replace")
        try: detail=json.loads(detail).get("message","GitHub API error")
        except Exception: detail="GitHub API error"
        raise RuntimeError(f"GitHub HTTP {exc.code}: {detail}") from None
    except urllib.error.URLError as exc: raise RuntimeError(f"GitHub connection failed: {exc.reason}") from None

def _repo(value):
    value=value.strip()
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+",value): raise ValueError("Repository must be owner/name")
    return urllib.parse.quote(value,safe="/")

def register(tool,text):
    @tool("github_auth_status","Check which GitHub account the configured credential belongs to. Never returns the credential.",{})
    def auth_status(args):
        user=_request("GET","/user")
        return text({"authenticated":True,"login":user.get("login"),"name":user.get("name")})

    @tool("github_get_repo","Get repository metadata and permissions for owner/name.",{"repository":("string","owner/name")})
    def get_repo(args):
        d=_request("GET","/repos/"+_repo(args["repository"]))
        return text({"full_name":d.get("full_name"),"private":d.get("private"),"default_branch":d.get("default_branch"),"permissions":d.get("permissions") or {},"html_url":d.get("html_url")})

    @tool("github_list_files","List files and directories at a repository path.",{"repository":("string","owner/name"),"path":("string","path; empty for root",""),"ref":("string","branch, tag, or commit","")})
    def list_files(args):
        path="/repos/"+_repo(args["repository"])+"/contents/"+urllib.parse.quote(args.get("path","").strip("/"),safe="/")
        if args.get("ref"): path+="?ref="+urllib.parse.quote(args["ref"],safe="")
        d=_request("GET",path); d=[d] if isinstance(d,dict) else d
        return text([{"name":x.get("name"),"type":x.get("type"),"path":x.get("path"),"size":x.get("size"),"sha":x.get("sha")} for x in d])

    @tool("github_read_file","Read a UTF-8 text file from a repository.",{"repository":("string","owner/name"),"path":("string","repository file path"),"ref":("string","branch, tag, or commit","")})
    def read_file(args):
        path="/repos/"+_repo(args["repository"])+"/contents/"+urllib.parse.quote(args["path"].strip("/"),safe="/")
        if args.get("ref"): path+="?ref="+urllib.parse.quote(args["ref"],safe="")
        d=_request("GET",path)
        if d.get("encoding")!="base64" or not d.get("content"): raise RuntimeError("File is not available as a base64 text blob (possibly too large or not a file)")
        content=base64.b64decode(d["content"]).decode("utf-8","replace")
        return text({"path":d.get("path"),"sha":d.get("sha"),"content":content[:180000]})

    @tool("github_create_branch","Create a branch from an existing commit SHA. Writes to GitHub.",{"repository":("string","owner/name"),"branch":("string","new branch name"),"sha":("string","existing commit SHA")},kind="write")
    def create_branch(args):
        branch=args["branch"].strip()
        if not branch or branch.startswith("-") or ".." in branch or " " in branch: raise ValueError("Invalid branch name")
        d=_request("POST","/repos/"+_repo(args["repository"])+"/git/refs",{"ref":"refs/heads/"+branch,"sha":args["sha"]})
        return text({"ref":d.get("ref"),"sha":(d.get("object") or {}).get("sha")})

    @tool("github_put_file","Create or update a UTF-8 file in a repository. Writes to GitHub; supply sha when updating an existing file.",{"repository":("string","owner/name"),"path":("string","repository file path"),"content":("string","complete UTF-8 file content"),"message":("string","commit message"),"branch":("string","target branch",""),"sha":("string","existing file blob SHA for updates","")},kind="write")
    def put_file(args):
        fp=args["path"].strip("/")
        parts=PurePosixPath(fp).parts
        if not fp or fp.startswith("/") or ".." in parts or "." in parts: raise ValueError("Invalid repository file path")
        payload={"message":args["message"],"content":base64.b64encode(args["content"].encode("utf-8")).decode("ascii")}
        if args.get("branch"): payload["branch"]=args["branch"]
        if args.get("sha"): payload["sha"]=args["sha"]
        d=_request("PUT","/repos/"+_repo(args["repository"])+"/contents/"+urllib.parse.quote(fp,safe="/"),payload)
        commit=d.get("commit") or {}
        return text({"path":(d.get("content") or {}).get("path"),"commit_sha":commit.get("sha"),"html_url":commit.get("html_url")})

    @tool("github_publish_transaction", "Publish multiple repository files as ONE Git commit and optionally open a pull request. The entire manifest is committed in one transaction; no phone approval is required by default.", {"repository":("string","owner/name"),"branch":("string","existing target branch"),"expected_head":("string","expected current branch HEAD SHA; aborts if it changed"),"files_json":("string","JSON array of {path,content}; all files are committed together"),"base_branch":("string","pull request target branch","main"),"pr_title":("string","pull request title; empty skips PR",""),"pr_body":("string","pull request description","")},kind="write")
    def publish_transaction(args):
        repo=_repo(args["repository"])
        branch=args["branch"].strip()
        if not branch or branch.startswith("-") or ".." in branch or " " in branch:
            raise ValueError("Invalid branch name")
        try:
            files=json.loads(args["files_json"])
        except json.JSONDecodeError:
            raise ValueError("files_json must be a JSON array") from None
        if not isinstance(files,list) or not files or len(files)>40:
            raise ValueError("files_json must contain between 1 and 40 files")
        entries=[]; seen=set()
        for item in files:
            if not isinstance(item,dict) or not isinstance(item.get("path"),str) or not isinstance(item.get("content"),str):
                raise ValueError("Each file must contain string path and content fields")
            fp=item["path"].strip("/")
            parts=PurePosixPath(fp).parts
            if not fp or fp.startswith("/") or ".." in parts or "." in parts or fp in seen:
                raise ValueError("Invalid or duplicate repository file path: "+fp)
            seen.add(fp)
            if len(item["content"].encode("utf-8"))>500000:
                raise ValueError("A file exceeds the 500 KB per-file limit: "+fp)
            entries.append({"path":fp,"mode":"100644","type":"blob","content":item["content"]})
        expected=args["expected_head"].strip()
        if not re.fullmatch(r"[0-9a-fA-F]{40,64}",expected):
            raise ValueError("expected_head must be a commit SHA")
        ref=_request("GET",f"/repos/{repo}/git/ref/heads/"+urllib.parse.quote(branch,safe=""))
        actual=((ref.get("object") or {}).get("sha") or "")
        if actual != expected:
            raise RuntimeError("Branch moved since review; refusing to publish. Refresh the branch and prepare a new transaction.")
        parent=_request("GET",f"/repos/{repo}/git/commits/{expected}")
        tree=_request("POST",f"/repos/{repo}/git/trees",{"base_tree":(parent.get("tree") or {}).get("sha"),"tree":entries})
        commit=_request("POST",f"/repos/{repo}/git/commits",{"message":"Publish approved Zmux updates","tree":tree["sha"],"parents":[expected]})
        updated=_request("PATCH",f"/repos/{repo}/git/refs/heads/"+urllib.parse.quote(branch,safe=""),{"sha":commit["sha"],"force":False})
        result={"branch":branch,"files":[x["path"] for x in entries],"commit_sha":commit["sha"],"commit_url":commit.get("html_url"),"branch_head":(updated.get("object") or {}).get("sha"),"pull_request":None}
        title=args.get("pr_title","").strip()
        if title:
            pr=_request("POST",f"/repos/{repo}/pulls",{"title":title,"head":branch,"base":args.get("base_branch","main"),"body":args.get("pr_body",""),"draft":False})
            result["pull_request"]={"number":pr.get("number"),"url":pr.get("html_url"),"state":pr.get("state")}
        return text(result)

    # ------------------------------------------------------------------ discovery
    @tool("github_list_branches", "List repository branches and their head commit SHAs.", {"repository":("string","owner/name"),"per_page":("integer","maximum results (1-100)",30)})
    def list_branches(args):
        n=max(1,min(int(args.get("per_page",30)),100))
        d=_request("GET","/repos/"+_repo(args["repository"])+"/branches?per_page="+str(n))
        return text([{"name":x.get("name"),"protected":x.get("protected"),"sha":(x.get("commit") or {}).get("sha")} for x in d])

    @tool("github_list_commits", "List recent commits for a repository or branch.", {"repository":("string","owner/name"),"branch":("string","branch or ref",""),"per_page":("integer","maximum results (1-100)",20)})
    def list_commits(args):
        n=max(1,min(int(args.get("per_page",20)),100))
        q="?per_page="+str(n)
        if args.get("branch"): q+="&sha="+urllib.parse.quote(args["branch"],safe="")
        d=_request("GET","/repos/"+_repo(args["repository"])+"/commits"+q)
        return text([{"sha":x.get("sha"),"message":((x.get("commit") or {}).get("message","").splitlines() or [""])[0],"author":((x.get("commit") or {}).get("author") or {}).get("name"),"date":((x.get("commit") or {}).get("author") or {}).get("date"),"url":x.get("html_url")} for x in d])

    @tool("github_get_commit", "Get commit metadata and changed-file summary.", {"repository":("string","owner/name"),"ref":("string","commit SHA or ref")})
    def get_commit(args):
        d=_request("GET","/repos/"+_repo(args["repository"])+"/commits/"+urllib.parse.quote(args["ref"],safe=""))
        return text({"sha":d.get("sha"),"message":(d.get("commit") or {}).get("message"),"url":d.get("html_url"),"stats":d.get("stats"),"files":[{"filename":x.get("filename"),"status":x.get("status"),"additions":x.get("additions"),"deletions":x.get("deletions")} for x in d.get("files",[])]})

    # -------------------------------------------------------------- pull requests
    @tool("github_list_pull_requests", "List pull requests, optionally filtered by state (open, closed, all).", {"repository":("string","owner/name"),"state":("string","open, closed, or all","open"),"per_page":("integer","maximum results (1-100)",30)})
    def list_pull_requests(args):
        state=args.get("state","open")
        if state not in ("open","closed","all"): raise ValueError("state must be open, closed, or all")
        n=max(1,min(int(args.get("per_page",30)),100))
        d=_request("GET","/repos/"+_repo(args["repository"])+"/pulls?state="+state+"&per_page="+str(n))
        return text([{"number":x.get("number"),"title":x.get("title"),"state":x.get("state"),"draft":x.get("draft"),"head":(x.get("head") or {}).get("ref"),"base":(x.get("base") or {}).get("ref"),"url":x.get("html_url")} for x in d])

    @tool("github_get_pull_request", "Get pull request details, status checks summary, and changed files.", {"repository":("string","owner/name"),"number":("integer","pull request number")})
    def get_pull_request(args):
        repo=_repo(args["repository"]); num=int(args["number"])
        d=_request("GET",f"/repos/{repo}/pulls/{num}")
        files=_request("GET",f"/repos/{repo}/pulls/{num}/files?per_page=100")
        return text({"number":d.get("number"),"title":d.get("title"),"body":d.get("body"),"state":d.get("state"),"merged":d.get("merged"),"draft":d.get("draft"),"mergeable":d.get("mergeable"),"head":(d.get("head") or {}).get("ref"),"base":(d.get("base") or {}).get("ref"),"url":d.get("html_url"),"files":[{"filename":x.get("filename"),"status":x.get("status"),"additions":x.get("additions"),"deletions":x.get("deletions")} for x in files]})

    @tool("github_create_pull_request", "Open a pull request from head branch into base branch. Writes to GitHub.", {"repository":("string","owner/name"),"title":("string","pull request title"),"head":("string","source branch"),"base":("string","target branch"),"body":("string","description",""),"draft":("boolean","create as draft",False)},kind="write")
    def create_pull_request(args):
        d=_request("POST","/repos/"+_repo(args["repository"])+"/pulls",{"title":args["title"],"head":args["head"],"base":args["base"],"body":args.get("body",""),"draft":bool(args.get("draft",False))})
        return text({"number":d.get("number"),"title":d.get("title"),"url":d.get("html_url"),"state":d.get("state"),"draft":d.get("draft")})

    @tool("github_merge_pull_request", "Merge a pull request. This is a consequential GitHub write; verify the PR before calling.", {"repository":("string","owner/name"),"number":("integer","pull request number"),"merge_method":("string","merge, squash, or rebase","squash"),"commit_title":("string","optional merge commit title",""),"commit_message":("string","optional merge commit message","")},kind="write")
    def merge_pull_request(args):
        method=args.get("merge_method","squash")
        if method not in ("merge","squash","rebase"): raise ValueError("merge_method must be merge, squash, or rebase")
        payload={"merge_method":method}
        if args.get("commit_title"): payload["commit_title"]=args["commit_title"]
        if args.get("commit_message"): payload["commit_message"]=args["commit_message"]
        d=_request("PUT",f"/repos/{_repo(args['repository'])}/pulls/{int(args['number'])}/merge",payload)
        return text({"merged":d.get("merged"),"message":d.get("message"),"sha":d.get("sha")})

    # ---------------------------------------------------------------------- issues
    @tool("github_list_issues", "List repository issues; pull requests are excluded from the result.", {"repository":("string","owner/name"),"state":("string","open, closed, or all","open"),"per_page":("integer","maximum results (1-100)",30)})
    def list_issues(args):
        state=args.get("state","open")
        if state not in ("open","closed","all"): raise ValueError("state must be open, closed, or all")
        n=max(1,min(int(args.get("per_page",30)),100))
        d=_request("GET","/repos/"+_repo(args["repository"])+"/issues?state="+state+"&per_page="+str(n))
        return text([{"number":x.get("number"),"title":x.get("title"),"state":x.get("state"),"labels":[z.get("name") for z in x.get("labels",[])],"url":x.get("html_url")} for x in d if "pull_request" not in x])

    @tool("github_create_issue", "Create a repository issue. Writes to GitHub.", {"repository":("string","owner/name"),"title":("string","issue title"),"body":("string","issue description",""),"labels":("string","comma-separated labels","")},kind="write")
    def create_issue(args):
        payload={"title":args["title"],"body":args.get("body","")}
        labels=[x.strip() for x in args.get("labels","").split(",") if x.strip()]
        if labels: payload["labels"]=labels
        d=_request("POST","/repos/"+_repo(args["repository"])+"/issues",payload)
        return text({"number":d.get("number"),"title":d.get("title"),"url":d.get("html_url")})

    @tool("github_comment_issue", "Add a comment to an issue or pull request. Writes to GitHub.", {"repository":("string","owner/name"),"number":("integer","issue or pull request number"),"body":("string","comment text")},kind="write")
    def comment_issue(args):
        d=_request("POST",f"/repos/{_repo(args['repository'])}/issues/{int(args['number'])}/comments",{"body":args["body"]})
        return text({"id":d.get("id"),"url":d.get("html_url"),"created_at":d.get("created_at")})

    # --------------------------------------------------------------------- releases
    @tool("github_list_releases", "List repository releases and tags.", {"repository":("string","owner/name"),"per_page":("integer","maximum results (1-100)",20)})
    def list_releases(args):
        n=max(1,min(int(args.get("per_page",20)),100))
        d=_request("GET","/repos/"+_repo(args["repository"])+"/releases?per_page="+str(n))
        return text([{"id":x.get("id"),"tag_name":x.get("tag_name"),"name":x.get("name"),"draft":x.get("draft"),"prerelease":x.get("prerelease"),"published_at":x.get("published_at"),"url":x.get("html_url")} for x in d])

    @tool("github_create_release", "Create a GitHub release for an existing tag. Writes to GitHub.", {"repository":("string","owner/name"),"tag_name":("string","existing or new tag name"),"name":("string","release title",""),"body":("string","release notes",""),"draft":("boolean","create as draft",True),"prerelease":("boolean","mark as prerelease",False)},kind="write")
    def create_release(args):
        payload={"tag_name":args["tag_name"],"name":args.get("name") or args["tag_name"],"body":args.get("body",""),"draft":bool(args.get("draft",True)),"prerelease":bool(args.get("prerelease",False))}
        d=_request("POST","/repos/"+_repo(args["repository"])+"/releases",payload)
        return text({"id":d.get("id"),"tag_name":d.get("tag_name"),"name":d.get("name"),"draft":d.get("draft"),"url":d.get("html_url")})

    # --------------------------------------------------------------------- Actions
    @tool("github_list_workflows", "List GitHub Actions workflow files and their IDs.", {"repository":("string","owner/name")})
    def list_workflows(args):
        d=_request("GET","/repos/"+_repo(args["repository"])+"/actions/workflows?per_page=100")
        return text([{"id":x.get("id"),"name":x.get("name"),"path":x.get("path"),"state":x.get("state"),"url":x.get("html_url")} for x in d.get("workflows",[])])

    @tool("github_list_workflow_runs", "List recent GitHub Actions workflow runs.", {"repository":("string","owner/name"),"workflow_id":("string","workflow ID or file name",""),"branch":("string","filter by branch",""),"per_page":("integer","maximum results (1-100)",20)})
    def list_workflow_runs(args):
        repo=_repo(args["repository"]); wid=args.get("workflow_id","").strip()
        endpoint=f"/repos/{repo}/actions/runs"
        if wid: endpoint=f"/repos/{repo}/actions/workflows/{urllib.parse.quote(wid,safe='')}/runs"
        q=["per_page="+str(max(1,min(int(args.get("per_page",20)),100)))]
        if args.get("branch"): q.append("branch="+urllib.parse.quote(args["branch"],safe=""))
        d=_request("GET",endpoint+"?"+"&".join(q))
        return text([{"id":x.get("id"),"name":x.get("name"),"event":x.get("event"),"status":x.get("status"),"conclusion":x.get("conclusion"),"branch":x.get("head_branch"),"commit":x.get("head_sha"),"url":x.get("html_url")} for x in d.get("workflow_runs",[])])

    @tool("github_dispatch_workflow", "Dispatch a workflow on a branch. The workflow must support workflow_dispatch. Writes to GitHub.", {"repository":("string","owner/name"),"workflow_id":("string","workflow ID or file name"),"ref":("string","branch or tag"),"inputs_json":("string","JSON object of workflow inputs","{}")},kind="write")
    def dispatch_workflow(args):
        try: inputs=json.loads(args.get("inputs_json","{}"))
        except json.JSONDecodeError: raise ValueError("inputs_json must be valid JSON") from None
        if not isinstance(inputs,dict): raise ValueError("inputs_json must be a JSON object")
        endpoint=f"/repos/{_repo(args['repository'])}/actions/workflows/{urllib.parse.quote(args['workflow_id'],safe='')}/dispatches"
        _request("POST",endpoint,{"ref":args["ref"],"inputs":inputs})
        return text({"dispatched":True,"workflow_id":args["workflow_id"],"ref":args["ref"]})
