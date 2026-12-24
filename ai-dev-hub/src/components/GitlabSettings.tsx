import { useEffect, useState } from "react";
import {
  GitlabConnection,
  gitlabClearToken,
  gitlabGetSettings,
  gitlabSetBaseUrl,
  gitlabSetToken,
  gitlabTestConnection,
} from "../api/backend";
import { Button, InlineAlert, Input, StatusDot } from "./ui/primitives";
import { useOverlay } from "./ui/Overlay";

const SOURCE_LABEL: Record<string, string> = {
  keychain: "saved in keychain",
  env: "from environment",
  mcp: "from MCP config",
  none: "none",
};

function isValidHttpUrl(value: string): boolean {
  try {
    const u = new URL(value);
    return u.protocol === "http:" || u.protocol === "https:";
  } catch {
    return false;
  }
}

export function GitlabSettings() {
  const { toast, confirm } = useOverlay();
  const [baseUrl, setBaseUrl] = useState("");
  const [urlError, setUrlError] = useState<string | null>(null);
  const [token, setToken] = useState("");
  const [hasToken, setHasToken] = useState(false);
  const [tokenSource, setTokenSource] = useState("none");
  const [testing, setTesting] = useState(false);
  const [conn, setConn] = useState<GitlabConnection | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    gitlabGetSettings()
      .then((s) => {
        setBaseUrl(s.base_url ?? "");
        setHasToken(s.has_token);
        setTokenSource(s.token_source);
      })
      .catch((e) => setError(String(e)));
  }, []);

  async function saveBaseUrl(): Promise<boolean> {
    setError(null);
    const trimmed = baseUrl.trim();
    if (trimmed && !isValidHttpUrl(trimmed)) {
      setUrlError("Enter a valid http:// or https:// URL.");
      return false;
    }
    setUrlError(null);
    try {
      await gitlabSetBaseUrl(trimmed || null);
      if (trimmed) toast.success("Base URL saved");
      return true;
    } catch (e) {
      setError(String(e));
      return false;
    }
  }

  async function saveToken() {
    setError(null);
    if (!token.trim()) {
      setError("Enter a token first.");
      return;
    }
    try {
      await gitlabSetToken(token.trim());
      setToken("");
      setHasToken(true);
      setTokenSource("keychain");
      toast.success("Token saved to OS keychain");
    } catch (e) {
      setError(String(e));
    }
  }

  async function removeToken() {
    const ok = await confirm({
      title: "Remove saved GitLab token?",
      body: "Deletes the Personal Access Token from your OS keychain. GitLab browsing stops until you add a new token.",
      confirmText: "Remove token",
      danger: true,
    });
    if (!ok) return;
    try {
      await gitlabClearToken();
      setHasToken(false);
      setTokenSource("none");
      setConn(null);
      toast.info("Token removed");
    } catch (e) {
      setError(String(e));
    }
  }

  async function testConnection() {
    if (!(await saveBaseUrl())) return;
    setTesting(true);
    setError(null);
    setConn(null);
    try {
      const c = await gitlabTestConnection(baseUrl.trim() || undefined);
      setConn(c);
      setTokenSource(c.token_source);
    } catch (e) {
      setError(String(e));
    } finally {
      setTesting(false);
    }
  }

  return (
    <div className="flex flex-col">
      <div className="mb-4 flex items-center justify-between">
        <div>
          <h2 className="text-[14px] font-semibold">GitLab Connection</h2>
          <p className="mt-0.5 text-[12px]" style={{ color: "var(--text-secondary)" }}>
            Tokens are stored securely in your OS keychain — never written to plaintext files.
          </p>
        </div>
        <span className="inline-flex items-center gap-1.5 text-[11.5px]" style={{ color: hasToken ? "var(--led-green)" : "var(--text-muted)" }}>
          <StatusDot state={hasToken ? "running" : "stopped"} />
          {hasToken ? SOURCE_LABEL[tokenSource] ?? tokenSource : "no token"}
        </span>
      </div>

      <div className="border-t" style={{ borderColor: "var(--border-hairline)" }}>
        <div
          className="grid gap-3 border-b py-3.5 sm:grid-cols-[180px_1fr] items-start"
          style={{ borderColor: "var(--border-hairline)" }}
        >
          <label htmlFor="gl-base-url" className="text-[12px] font-medium pt-1">
            Base URL
          </label>
          <div>
            <Input
              id="gl-base-url"
              mono
              value={baseUrl}
              onChange={(e) => {
                setBaseUrl(e.target.value);
                if (urlError) setUrlError(null);
              }}
              onBlur={saveBaseUrl}
              placeholder="https://gitlab.mycompany.com"
            />
            {urlError && (
              <div className="mt-1 text-[11px]" style={{ color: "var(--led-red)" }}>
                {urlError}
              </div>
            )}
          </div>
        </div>

        <div
          className="grid gap-3 border-b py-3.5 sm:grid-cols-[180px_1fr] items-start"
          style={{ borderColor: "var(--border-hairline)" }}
        >
          <div>
            <label htmlFor="gl-token" className="block text-[12px] font-medium pt-1">
              Personal Access Token
            </label>
            <div className="text-[11px]" style={{ color: "var(--text-muted)" }}>
              api or read_api scope
            </div>
          </div>
          <div className="flex flex-col gap-2">
            <div className="flex items-center gap-2">
              <Input
                id="gl-token"
                type="password"
                mono
                value={token}
                onChange={(e) => setToken(e.target.value)}
                placeholder={hasToken ? "•••••••• (replace saved token)" : "glpat-…"}
                autoComplete="off"
              />
              <Button disabled={!token.trim()} onClick={saveToken}>
                Save
              </Button>
              {hasToken && (
                <Button variant="danger" onClick={removeToken}>
                  Clear
                </Button>
              )}
            </div>
          </div>
        </div>

        <div
          className="grid gap-3 border-b py-3.5 sm:grid-cols-[180px_1fr] items-center"
          style={{ borderColor: "var(--border-hairline)" }}
        >
          <span className="text-[12px] font-medium">Connection check</span>
          <div className="flex items-center justify-between gap-2">
            <span className="text-[12px]" style={{ color: "var(--text-secondary)" }}>
              {conn
                ? `Connected as ${conn.username}${conn.name ? ` (${conn.name})` : ""}`
                : "Verify URL and token against /api/v4/user"}
            </span>
            <Button variant="primary" loading={testing} onClick={testConnection}>
              Test connection
            </Button>
          </div>
        </div>
      </div>

      {error && <InlineAlert tone="error" title={error} className="mt-4" />}
      {conn && (
        <InlineAlert
          tone="success"
          title={`Authenticated as ${conn.username}`}
          description={`Token source: ${SOURCE_LABEL[conn.token_source] ?? conn.token_source}`}
          className="mt-4"
        />
      )}
    </div>
  );
}
