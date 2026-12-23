export type Point = [number, number];
export interface Vehicle { id: string; name: string; capabilities: string[]; capacity: number; color: string; }
export interface Parcel { id: string; stop: number; kind: string; window_start: number; window_end: number; units: number; }
export interface Assignment extends Parcel { vehicle: string; slot: number; }
export interface Schedule { status: string; method: string; assignments: Assignment[]; tried: number; runtime_ms: number; unassigned: number; conflict_score: number; structural_note: string | null; }
export interface Route { status: string; path: Point[]; cost: number | null; expanded: number; steps: number | null; end_phase: number; stops: Point[]; risk_aware: boolean; }
export interface VehicleRoute extends Route { vehicle: string; color: string; }
export interface Evidence { Weather?: number; RushHour?: number; DriverFatigue?: number; PublicEvent?: number; Congestion?: number; }
export interface Frame { slot: number; tick: number; vehicles: { id: string; position: Point; delivered: number; status: string }[]; rival: Point; delivered: number; cost: number; event: string; }
export interface Run { seed: number; configuration: string; delivered: number; total: number; on_time: number; on_time_rate: number; total_cost: number; interceptions: number; slips: number; replans: number; reschedules: number; events: {slot: number; type: string; message: string}[]; frames: Frame[]; schedule_status: string; }
export interface Bootstrap {
  team: string; members: [string,string][];
  instance: {id: string; size: number; grid: number[][]; start: Point; stops: Point[]; terrain_cost: Record<string,number>; rival: Point};
  project: {fleet_size: number; vehicle_capacity: number; parcels_per_day: number; stress_test_parcels: number; horizon_slots: number; charging_bays: number; risk_lambda: number; bn_extra_causes: string[]; disruptions: {slot:number;type:string;target:number}[]};
  vehicles: Vehicle[]; parcels: Parcel[]; schedule: Schedule; routes: VehicleRoute[]; risk_grid: number[][];
  risk: {nodes:string[];edges:[string,string][];sample_count:number; probabilities:Record<string,number[][]>;counts:Record<string,number[][]>};
  delay_probability: number; dispatcher: {configured:boolean;model:string};
}
export interface Dispatch { answer:string; calls:{tool:string;arguments:Record<string,unknown>;validated:boolean;result:unknown}[]; artifacts:{tool:string;data:unknown}[]; model:string; status:string; }
