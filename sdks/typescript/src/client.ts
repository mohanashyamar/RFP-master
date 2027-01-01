import { NexusTimeoutError } from "./errors.js";
import { HttpTransport, encodePath } from "./http.js";
import { collectItems, pageByLimit } from "./pagination.js";
import {
  citationsFromAnswer,
  isTerminalJob,
  type Answer,
  type ApiKeyCreated,
  type GenerateRequest,
  type HealthLive,
  type HealthReady,
  type HealthStatus,
  type IngestJob,
  type IngestStartResult,
  type IngestUploadResult,
  type NexusClientOptions,
  type ProjectList,
  type RetrievalFilters,
  type SearchResult,
  type StartIngestOptions,
  type StreamEvent,
  type TokenPair,
} from "./types.js";

export type UploadFile = Blob | { name: string; data: Blob | ArrayBuffer | Uint8Array | string };

export class NexusClient {
  private readonly http: HttpTransport;

  constructor(options: NexusClientOptions = {}) {
    this.http = new HttpTransport(options);
  }

  live(): Promise<HealthLive> {
    return this.http.request("GET", "/api/health/live");
  }

  ready(): Promise<HealthReady> {
    return this.http.request("GET", "/api/health/ready");
  }

  health(): Promise<HealthStatus> {
    return this.http.request("GET", "/api/health");
  }

  status(): Promise<Record<string, unknown>> {
    return this.http.request("GET", "/api/status");
  }

  async login(email: string, password: string, mfaCode?: string): Promise<TokenPair> {
    const tokens = await this.http.request<TokenPair>("POST", "/api/auth/login", {
      json: { email, password, ...(mfaCode ? { mfa_code: mfaCode } : {}) },
    });
    this.http.setAccessToken(tokens.access_token);
    return tokens;
  }

  async loginVendor(username: string, password: string): Promise<TokenPair> {
    const tokens = await this.http.request<TokenPair>("POST", "/api/auth/login/vendor", {
      json: { username, password },
    });
    this.http.setAccessToken(tokens.access_token);
    return tokens;
  }

  async loginOrg(username: string, password: string, orgId: string): Promise<TokenPair> {
    const tokens = await this.http.request<TokenPair>("POST", "/api/auth/login/org", {
      json: { username, password, org_id: orgId },
    });
    this.http.setAccessToken(tokens.access_token);
    this.http.orgId = orgId;
    return tokens;
  }

  async refresh(refreshToken: string): Promise<TokenPair> {
    const tokens = await this.http.request<TokenPair>("POST", "/api/auth/refresh", {
      json: { refresh_token: refreshToken },
    });
    this.http.setAccessToken(tokens.access_token);
    return tokens;
  }

  me(): Promise<Record<string, unknown>> {
    return this.http.request("GET", "/api/auth/me");
  }

  listOrganizations(): Promise<Record<string, unknown>> {
    return this.http.request("GET", "/api/organizations");
  }

  listOrgProjects(orgId?: string): Promise<{ org_id: string; project_ids: string[] }> {
    return this.http.request("GET", `/api/organizations/${encodePath(this.requireOrg(orgId))}/projects`);
  }

  connectionDetails(orgId?: string): Promise<Record<string, unknown>> {
    return this.http.request("GET", `/api/organizations/${encodePath(this.requireOrg(orgId))}/connection-details`);
  }

  cursorMcpConfig(): Promise<Record<string, unknown>> {
    return this.http.request("GET", "/api/mcp/cursor-config");
  }

  listProjects(orgId?: string): Promise<ProjectList> {
    return this.http.request("GET", "/api/projects", { params: { org_id: orgId ?? this.http.orgId } });
  }

  createProject(projectId: string, fields: Record<string, unknown> = {}): Promise<Record<string, unknown>> {
    return this.http.request("POST", "/api/projects", { json: { project_id: projectId, ...fields } });
  }

  getProject(projectId: string): Promise<Record<string, unknown>> {
    return this.http.request("GET", `/api/projects/${encodePath(projectId)}`);
  }

  updateProject(projectId: string, fields: Record<string, unknown>): Promise<Record<string, unknown>> {
    return this.http.request("PATCH", `/api/projects/${encodePath(projectId)}`, { json: fields });
  }

  deleteProject(projectId: string, hard = true): Promise<Record<string, unknown>> {
    return this.http.request("DELETE", `/api/projects/${encodePath(projectId)}`, { params: { hard } });
  }

  applyProject(projectId: string): Promise<Record<string, unknown>> {
    return this.http.request("POST", `/api/projects/${encodePath(projectId)}/apply`);
  }

  async upload(projectId: string, files: UploadFile[]): Promise<IngestUploadResult> {
    const form = new FormData();
    for (const file of files) {
      if (file instanceof Blob) {
        const name = "name" in file && typeof file.name === "string" ? file.name : "upload.bin";
        form.append("files", file, name);
      } else {
        form.append("files", toBlob(file.data), file.name);
      }
    }
    return this.http.request("POST", `/api/projects/${encodePath(projectId)}/ingest/upload`, { body: form });
  }

  async listIngestFiles(projectId: string): Promise<Record<string, unknown>[]> {
    const payload = await this.http.request<Record<string, unknown>>(
      "GET",
      `/api/projects/${encodePath(projectId)}/ingest/files`,
    );
    return collectItems(payload, "files");
  }

  startIngest(projectId: string, options: StartIngestOptions = {}): Promise<IngestStartResult> {
    const { idempotencyKey, ...body } = options;
    return this.http.request("POST", `/api/projects/${encodePath(projectId)}/ingest/start`, {
      json: {
        clean_first: false,
        sweep_removed_sources: true,
        priority: "standard",
        ...body,
      },
      headers: idempotencyKey ? { "Idempotency-Key": idempotencyKey } : undefined,
    });
  }

  ingestJob(projectId: string): Promise<IngestJob> {
    return this.http.request("GET", `/api/projects/${encodePath(projectId)}/ingest/job`);
  }

  async waitForIngest(projectId: string, timeoutMs = 600_000, pollIntervalMs = 1000): Promise<IngestJob> {
    const deadline = Date.now() + timeoutMs;
    while (true) {
      const job = await this.ingestJob(projectId);
      if (isTerminalJob(job)) return job;
      if (Date.now() >= deadline) {
        throw new NexusTimeoutError(`Ingest for ${projectId} did not finish within ${timeoutMs}ms`);
      }
      await new Promise((resolve) => setTimeout(resolve, pollIntervalMs));
    }
  }

  async ingestAndWait(projectId: string, files: UploadFile[], options: StartIngestOptions = {}): Promise<IngestJob> {
    await this.upload(projectId, files);
    await this.startIngest(projectId, options);
    return this.waitForIngest(projectId);
  }

  cancelIngest(projectId: string): Promise<Record<string, unknown>> {
    return this.http.request("POST", `/api/projects/${encodePath(projectId)}/ingest/cancel`);
  }

  search(projectId: string, query: string, options: RetrievalFilters & { max_results?: number; query_variants?: string[] } = {}): Promise<SearchResult> {
    return this.http.request("POST", `/api/projects/${encodePath(projectId)}/search`, {
      json: { query, max_results: 5, ...options },
    });
  }

  searchOrg(query: string, options: RetrievalFilters & { orgId?: string; max_results?: number } = {}): Promise<SearchResult> {
    const { orgId, ...rest } = options;
    return this.http.request("POST", `/api/organizations/${encodePath(this.requireOrg(orgId))}/search`, {
      json: { query, max_results: 5, generate: false, ...rest },
    });
  }

  async ask(
    projectId: string,
    question: string,
    options: RetrievalFilters & Partial<GenerateRequest> = {},
  ): Promise<Answer> {
    const payload = await this.http.request<Omit<Answer, "citations">>(
      "POST",
      `/api/projects/${encodePath(projectId)}/generate`,
      { json: { question, max_results: 5, ...options } },
    );
    return { ...payload, citations: citationsFromAnswer(payload) };
  }

  async askOrg(
    question: string,
    options: RetrievalFilters & { orgId?: string; max_results?: number } = {},
  ): Promise<Answer> {
    const { orgId, ...rest } = options;
    const payload = await this.http.request<Omit<Answer, "citations">>(
      "POST",
      `/api/organizations/${encodePath(this.requireOrg(orgId))}/generate`,
      { json: { question, max_results: 5, ...rest } },
    );
    return { ...payload, citations: citationsFromAnswer(payload) };
  }

  askStream(
    projectId: string,
    question: string,
    options: RetrievalFilters & { max_results?: number } = {},
  ): AsyncGenerator<StreamEvent> {
    return this.http.stream("POST", `/api/projects/${encodePath(projectId)}/generate/stream`, {
      question,
      max_results: 5,
      ...options,
    });
  }

  askOrgStream(
    question: string,
    options: RetrievalFilters & { orgId?: string; max_results?: number } = {},
  ): AsyncGenerator<StreamEvent> {
    const { orgId, ...rest } = options;
    return this.http.stream("POST", `/api/organizations/${encodePath(this.requireOrg(orgId))}/generate/stream`, {
      question,
      max_results: 5,
      ...rest,
    });
  }

  async listApiKeys(orgId?: string): Promise<Record<string, unknown>[]> {
    const payload = await this.http.request<Record<string, unknown>>(
      "GET",
      `/api/organizations/${encodePath(this.requireOrg(orgId))}/api-keys`,
    );
    return collectItems(payload, "keys");
  }

  createApiKey(options: { orgId?: string; label?: string; role?: string } = {}): Promise<ApiKeyCreated> {
    return this.http.request("POST", `/api/organizations/${encodePath(this.requireOrg(options.orgId))}/api-keys`, {
      json: { label: options.label, role: options.role ?? "member" },
    });
  }

  revokeApiKey(keyId: number, orgId?: string): Promise<Record<string, unknown>> {
    return this.http.request(
      "DELETE",
      `/api/organizations/${encodePath(this.requireOrg(orgId))}/api-keys/${keyId}`,
    );
  }

  async listAuditEvents(options: { orgId?: string; limit?: number } = {}): Promise<Record<string, unknown>[]> {
    const payload = await this.http.request<Record<string, unknown>>(
      "GET",
      `/api/organizations/${encodePath(this.requireOrg(options.orgId))}/audit-events`,
      { params: { limit: options.limit ?? 100 } },
    );
    return collectItems(payload, "events");
  }

  listAllAuditEvents(orgId?: string, pageSize = 100): Promise<Record<string, unknown>[]> {
    return pageByLimit((limit) => this.listAuditEvents({ orgId, limit }), pageSize);
  }

  private requireOrg(orgId?: string): string {
    const value = (orgId ?? this.http.orgId ?? "").trim();
    if (!value) throw new Error("orgId is required (pass orgId or construct the client with orgId)");
    return value;
  }
}

function toBlob(data: Blob | ArrayBuffer | Uint8Array | string): Blob {
  if (data instanceof Blob) return data;
  if (typeof data === "string") return new Blob([data]);
  if (data instanceof ArrayBuffer) return new Blob([data]);
  const copy = new Uint8Array(data.byteLength);
  copy.set(data);
  return new Blob([copy.buffer]);
}
