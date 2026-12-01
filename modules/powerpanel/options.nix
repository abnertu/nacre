# Typed PowerPanel shutdown thresholds and daemon policy.
{ lib }:
let
  inherit (lib) mkOption types;
  bounded = low: high: types.ints.between low high;
in
{
  enable = lib.mkEnableOption "management of the CyberPower PowerPanel UPS daemon";
  powerfailDelay = mkOption {
    type = bounded 0 3600;
    default = 60;
    description = "Seconds after a power failure before the power failure script and shutdown run.";
  };
  powerfailActive = mkOption {
    type = types.bool;
    default = true;
    description = "Whether the daemon runs the power failure script on a power failure.";
  };
  powerfailCmdPath = mkOption {
    type = types.str;
    default = "/etc/powerpanel/pwrstatd-powerfail.sh";
    description = "Path of the power failure script.";
  };
  powerfailDuration = mkOption {
    type = bounded 0 3600;
    default = 0;
    description = "Time limit, in seconds, of the power failure script.";
  };
  powerfailShutdown = mkOption {
    type = types.bool;
    default = false;
    description = "Whether the daemon shuts down the system at once on a power failure. When false, only a Battery Low event can start the shutdown.";
  };
  lowbattThreshold = mkOption {
    type = bounded 0 90;
    default = 35;
    description = "Battery capacity, in percent, below which a Battery Low event occurs.";
  };
  runtimeThreshold = mkOption {
    type = bounded 0 3600;
    default = 300;
    description = "Remaining runtime, in seconds, below which a Battery Low event occurs.";
  };
  lowbattActive = mkOption {
    type = types.bool;
    default = true;
    description = "Whether the daemon runs the Battery Low script on a Battery Low event.";
  };
  lowbattCmdPath = mkOption {
    type = types.str;
    default = "/etc/powerpanel/pwrstatd-lowbatt.sh";
    description = "Path of the Battery Low script.";
  };
  lowbattDuration = mkOption {
    type = bounded 0 60;
    default = 0;
    description = "Time limit, in seconds, of the Battery Low script.";
  };
  lowbattShutdown = mkOption {
    type = types.bool;
    default = true;
    description = "Whether the daemon shuts down the system on a Battery Low event.";
  };
  enableAlarm = mkOption {
    type = types.bool;
    default = true;
    description = "Whether the UPS sounds its alarm.";
  };
  shutdownSustain = mkOption {
    type = bounded 0 3600;
    default = 600;
    description = "Seconds that the system has to shut down before the UPS cuts power.";
  };
  turnUpsOff = mkOption {
    type = types.bool;
    default = true;
    description = "Whether the daemon turns the UPS off after the system shutdown starts.";
  };
  upsPollingRate = mkOption {
    type = bounded 1 60;
    default = 3;
    description = "Interval, in seconds, between UPS polls.";
  };
  upsRetryRate = mkOption {
    type = bounded 1 300;
    default = 10;
    description = "Interval, in seconds, between retries while the daemon finds no UPS.";
  };
  prohibitClientAccess = mkOption {
    type = types.bool;
    default = false;
    description = "Whether the daemon refuses client tools such as pwrstat.";
  };
  allowedDeviceNodes = mkOption {
    type = types.str;
    default = "";
    description = "Device node paths that the daemon may use for the UPS, separated by semicolons. Empty allows all.";
  };
  hibernate = mkOption {
    type = types.bool;
    default = false;
    description = "Whether the system hibernates instead of shutting down on a power event.";
  };
  cloudActive = mkOption {
    type = types.bool;
    default = false;
    description = "Whether the daemon connects to the CyberPower cloud service.";
  };
  cloudAccount = mkOption {
    type = types.str;
    default = "";
    description = "Account of the CyberPower cloud service.";
  };
  extraConfig = mkOption {
    type = types.lines;
    default = "";
    description = "Raw lines appended to pwrstatd.conf.";
  };
}
