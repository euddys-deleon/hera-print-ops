export type Role = "admin" | "production_manager" | "operator" | "requester" | "viewer";

export interface Session {
  user: { id: string; email: string; full_name: string; role: Role; department: string | null; company?: string | null; job_title?: string | null };
  csrf_token: string;
  expires_at: string;
  permissions: string[];
}

export type CapabilityState = "declared" | "verified" | "failed" | "unsupported";

export interface Snapshot {
  state: string;
  raw_state: string;
  observed_at: string;
  file_name: string | null;
  progress: number | null;
  layer: number | null;
  total_layers: number | null;
  elapsed_s: number | null;
  remaining_s: number | null;
  nozzle_temp: number | null;
  nozzle_target: number | null;
  bed_temp: number | null;
  bed_target: number | null;
  chamber_temp: number | null;
  job_weight_estimate_g: number | null;
  camera_url: string | null;
  firmware_version: string | null;
  error_code: string | null;
}

export interface Printer {
  id: string;
  name: string;
  manufacturer: string;
  model: string;
  serial_number: string | null;
  kind: "fdm" | "laser" | "resin" | "other";
  connector: "flashforge_http" | "moonraker" | "manual";
  ip_address: string | null;
  port: number | null;
  build_x_mm: string | null;
  build_y_mm: string | null;
  build_z_mm: string | null;
  color_channels: number;
  has_camera: boolean;
  compatible_materials: string[];
  commissioned_on: string | null;
  notes: string | null;
  operational_status: "active" | "maintenance" | "inactive";
  connection_status: string;
  last_checked_at: string | null;
  last_seen_at: string | null;
  last_snapshot: Snapshot | null;
  firmware_version: string | null;
  has_credentials: boolean;
  display_state: string;
  capabilities: { capability: string; state: CapabilityState; checked_at: string | null; evidence: string | null }[];
  channels: { index: number; spool_id: string | null }[];
}

export interface MaterialType {
  id: number;
  code: string;
  name: string;
  min_stock_g: string | null;
}

export interface Spool {
  id: string;
  code: string;
  brand: string;
  material_type: MaterialType;
  color_name: string;
  color_hex: string | null;
  initial_net_weight_g: string;
  empty_spool_weight_g: string | null;
  purchase_price: string;
  currency: string;
  cost_per_g: string;
  supplier: string | null;
  location: string | null;
  status: "sealed" | "in_use" | "empty" | "archived";
  remaining_g: string;
  reserved_g: string;
  available_g: string;
  remaining_value: string;
  low_stock_threshold_g: string;
  is_low: boolean;
}

export interface Movement {
  id: number;
  kind: string;
  quantity_g: string;
  reason: string | null;
  created_at: string;
}

export interface Dashboard {
  generated_at: string;
  printers: { registered: number; by_state: Record<string, number> };
  requests: { available: false; reason: string } | {
    available: true; to_decide: number; queued: number; in_production: number; ready: number; late: number;
    running: { id: string; code: string; title: string; status: RequestStatus; process: "print_3d" | "laser"; progress_pct: number; printer_name: string | null }[];
  };
  materials: {
    spools_active: number;
    remaining_g: string;
    reserved_g: string;
    available_g: string;
    by_material: { code: string; remaining_g: string; spools: number; min_stock_g: string | null; below_minimum: boolean }[];
    by_color: { material: string; color_name: string; color_hex: string | null; remaining_g: string }[];
    low_spools: { id: string; code: string; material: string; color_name: string; color_hex: string | null; remaining_g: string; threshold_g: string }[];
  };
  economics: {
    currency: string;
    inventory_value: string;
    last_30_days: Record<string, { grams: string; cost: string }>;
  };
  activity: { id: number; at: string; action: string; summary: string }[];
  recent_movements: { id: number; spool_code: string; kind: string; quantity_g: string; reason: string | null; created_at: string }[];
}

export interface ApiKey {
  id: string;
  name: string;
  prefix: string;
  scopes: string[];
  created_at: string;
  expires_at: string | null;
  last_used_at: string | null;
  revoked_at: string | null;
}

export interface McpTool {
  name: string;
  title: string | null;
  description: string;
  input_schema?: { properties?: Record<string, unknown> } | null;
}

export interface Integration {
  id: string;
  name: string;
  kind: "http_api" | "mcp_server" | "webhook";
  base_url: string;
  auth_type: "none" | "bearer" | "header";
  auth_header_name: string | null;
  has_secret: boolean;
  events: string[];
  enabled: boolean;
  last_test_at: string | null;
  last_test_ok: boolean | null;
  last_test_detail: string | null;
  tools_cache: McpTool[] | null;
  created_at: string;
}

export interface IntegrationCatalog {
  scopes: { scope: string; label: string; allowed_for_you: boolean }[];
  events: { event: string; label: string }[];
  mcp: { endpoint: string; transport: string; auth: string; tools: { name: string; title: string | null; description: string; read_only: boolean }[] };
  rest: { base: string; auth: string };
  outbound_allow_private: boolean;
}

export interface Delivery {
  id: number;
  action: string;
  ok: boolean;
  status_code: number | null;
  duration_ms: number | null;
  error: string | null;
  created_at: string;
}

export interface ManagedUser {
  id: string;
  email: string;
  full_name: string;
  role: Role;
  department: string | null;
  company?: string | null;
  job_title?: string | null;
  is_active: boolean;
  created_at: string | null;
  last_login_at: string | null;
  active_sessions: number | null;
}

export type RecoveryRequest = { user_id: string; email: string; full_name: string; requested_at: string };

export type RequestStatus =
  | "received" | "reviewing" | "approved" | "queued" | "printing"
  | "post_processing" | "ready" | "delivered" | "rejected" | "cancelled";
export type RequestPriority = "low" | "normal" | "high" | "urgent";

export interface RequestFile { id: string; filename: string; kind: "image" | "model" | "document"; content_type: string; size: number; created_at: string }

export interface PrintRequest {
  id: string;
  number: number;
  code: string;
  title: string;
  description: string | null;
  width_mm: string | null;
  depth_mm: string | null;
  height_mm: string | null;
  color: string;
  material: string | null;
  quantity: number;
  priority: RequestPriority;
  needed_by: string | null;
  status: RequestStatus;
  status_note: string | null;
  progress_pct: number;
  overall_pct: number | null;
  ahead: number | null;
  printer_name: string | null;
  created_at: string;
  updated_at: string;
  files: RequestFile[];
  events: { at: string; status: RequestStatus; note: string | null }[];
  process: "print_3d" | "laser";
  laser_operation: "cut" | "engrave" | "both" | null;
  project_id: string | null;
  project_name: string | null;
  cost: CostOut | null;
  external?: { integration_name: string; external_id: string; external_requester: string | null; push_pending: boolean; last_error: string | null } | null;
  requester_name: string | null;
  requester: { id: string; full_name: string; email: string; company: string | null; job_title: string | null; department: string | null } | null;
  internal_priority: number | null;
  is_mine: boolean;
  internal_notes: string | null;
}

export interface CostBreakdown {
  grams: string | null; machine_hours: string | null; labor_hours: string | null;
  material: string | null; machine: string | null; labor: string | null; overhead: string | null; total: string | null;
  missing: string[];
}
export interface CostOut {
  cost_per_gram: string | null; cost_per_gram_source: string | null; cost_spool_id: string | null;
  estimated: CostBreakdown; actual: CostBreakdown;
}
export interface CostSettings { machine_hour_rate: string; laser_hour_rate: string; labor_hour_rate: string; overhead_pct: string }

export interface Project {
  id: string; name: string; client: string | null; description: string | null; status: "active" | "closed";
  due_date: string | null; created_at: string; requests_total: number; requests_open: number;
  progress_pct: number | null; est_total: string | null; est_incomplete: boolean;
}

export interface MaintenanceTask {
  id: string; printer_id: string; printer_name: string; name: string; instructions: string | null;
  interval_days: number; is_active: boolean; last_done_at: string | null; due_at: string; days_left: number;
  state: "ok" | "soon" | "overdue";
}
export interface MaintenanceLog {
  id: string; printer_id: string; printer_name: string; task_id: string | null; task_name: string | null;
  kind: "preventive" | "corrective"; done_at: string; summary: string; notes: string | null;
  cost: string | null; downtime_hours: string | null; by: string;
}

export interface ReportSummary {
  days: number;
  since: string;
  requests: {
    created: number; delivered: number; rejected: number; cancelled: number; open: number; pieces_delivered: number;
    avg_lead_days: number | null; on_time: number; with_due_date: number;
    by_status: { status: RequestStatus; label: string; count: number }[];
    by_process: Record<string, number>;
    top_colors: { name: string; count: number }[];
    top_materials: { name: string; count: number }[];
  };
  companies: { company: string; created: number; delivered: number; pieces: number }[] | null;
  weekly: { week: string; created: number; delivered: number }[];
  material_g: { consumption: number; loss: number; waste: number };
  maintenance: { done: number; corrective: number; cost: number; downtime_hours: number; overdue: number; soon: number };
  costs: { delivered_actual_total: number; with_actual: number; without_actual: number } | null;
}

// ---------------------------------------------------------------- sincronización de solicitudes
export interface RequestSyncConfig {
  integration_id: string;
  enabled: boolean;
  interval_minutes: number;
  import_new: boolean;
  list_path: string;
  items_path: string | null;
  fields: Record<string, string>;
  filter_field: string | null;
  filter_values: string[];
  status_in: Record<string, RequestStatus>;
  status_out: Partial<Record<RequestStatus, string>>;
  push_method: "PATCH" | "PUT" | "POST";
  push_path: string;
  push_body: unknown;
  last_run_at: string | null;
  last_ok: boolean | null;
  last_detail: string | null;
  last_counts: Record<string, number> | null;
  pending: number;
  failing: number;
  linked: number;
}

export interface RequestSyncCatalog {
  fields: Record<string, string>;
  placeholders: Record<string, string>;
  scheduler: boolean;
}

export interface SyncPreview {
  ok: boolean;
  detail: string;
  total: number;
  items: Record<string, string | null>[];
  unmapped_status: string[];
}

export interface SyncLink {
  request_id: string;
  code: string;
  title: string;
  status: RequestStatus;
  external_id: string;
  external_status: string | null;
  external_requester: string | null;
  pushed_status: string | null;
  push_pending: boolean;
  push_attempts: number;
  last_error: string | null;
  last_pulled_at: string | null;
  last_pushed_at: string | null;
}
