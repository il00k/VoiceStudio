export type DistributionTarget = "direct";

export type ApplicationUpdateOwner = "application";
export type RuntimeCodePolicy = "user-initiated-download";
export type FileAccessPolicy = "user-selected";
export type SigningPolicy = "platform";

export interface DistributionProfile {
  readonly target: DistributionTarget;
  readonly applicationUpdates: ApplicationUpdateOwner;
  readonly runtimeCode: RuntimeCodePolicy;
  readonly fileAccess: FileAccessPolicy;
  readonly signing: SigningPolicy;
}

export const DISTRIBUTION_TARGETS: readonly DistributionTarget[];
export const DISTRIBUTION_PROFILES: Readonly<Record<DistributionTarget, DistributionProfile>>;
export const DISTRIBUTION_TARGET: DistributionTarget;
export const DISTRIBUTION_PROFILE: DistributionProfile;
export function resolveDistributionTarget(value?: unknown): DistributionTarget;
export function distributionProfile(target?: unknown): DistributionProfile;
