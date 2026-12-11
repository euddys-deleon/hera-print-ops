export type Role = "admin" | "production_manager" | "operator" | "requester" | "viewer";

export interface Session {
  user: { id: string; email: string; full_name: string; role: Role; department: string | null };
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
  jobs: { available: boolean; reason?: string };
  requests: { available: boolean; reason?: string };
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
    production_cost: { available: boolean; reason?: string };
  };
  activity: { id: number; at: string; action: string; summary: string }[];
  recent_movements: { id: number; spool_code: string; kind: string; quantity_g: string; reason: string | null; created_at: string }[];
}
