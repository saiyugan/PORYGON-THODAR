using System;
using System.Collections.Generic;

namespace Thodar.Core
{
    /// <summary>
    /// Where a value came from. Never promoted: a SIMULATED value stays SIMULATED all the way to the screen.
    /// MEASURED is reserved for a genuine hardware adapter (none exists yet in this project).
    /// </summary>
    public enum DataSource { Simulated, Recorded, Measured, Unavailable }

    /// <summary>State of the current value shown for a measurement.</summary>
    public enum MeasurementStatus
    {
        Live,          // fresh value from a connected device
        LowQuality,    // value present but fewer usable sensor channels than preferred
        Stale,         // the device stopped sending: the last value is history, not a live reading
        Unavailable,   // no value (missing data, no sensor, insufficient signal)
    }

    public enum LinkState { Connected, Reconnecting, Disconnected, NoData }

    public enum DeviceKind { WristUnit, RingChannel }

    public enum AlertLevel { None, Advisory, Warning, Limit }

    public static class Labels
    {
        public static string Of(DataSource s) => s switch
        {
            DataSource.Simulated => "SIMULATED",
            DataSource.Recorded => "RECORDED",
            DataSource.Measured => "MEASURED",
            _ => "UNAVAILABLE",
        };

        public static string Of(MeasurementStatus s) => s switch
        {
            MeasurementStatus.Live => "LIVE",
            MeasurementStatus.LowQuality => "LOW QUALITY",
            MeasurementStatus.Stale => "STALE",
            _ => "UNAVAILABLE",
        };

        public static string Of(LinkState s) => s switch
        {
            LinkState.Connected => "CONNECTED",
            LinkState.Reconnecting => "RECONNECTING",
            LinkState.Disconnected => "DISCONNECTED",
            _ => "NO DATA",
        };
    }

    /// <summary>Measurement kinds shown by the prototype. Units are fixed per kind.</summary>
    public static class Kinds
    {
        public const string HeartRate = "heart_rate";
        public const string SpO2 = "spo2";
        public const string Temperature = "temperature";

        public static readonly string[] All = { HeartRate, SpO2, Temperature };

        public static string Name(string kind) => kind switch
        {
            HeartRate => "Heart rate",
            SpO2 => "SpO\u2082",
            Temperature => "Temperature",
            _ => kind,
        };

        public static string Unit(string kind) => kind switch
        {
            HeartRate => "bpm",
            SpO2 => "%",
            Temperature => "\u00b0C",
            _ => "",
        };
    }

    /// <summary>A raw reading as delivered by a source (before staleness / availability rules).</summary>
    public sealed class RawReading
    {
        public string Kind;
        public double? Value;          // null = the source has no value for this kind right now
        public DateTime TimestampUtc;  // time the value was produced
        public string DeviceId;
        public string Note;            // optional reason when Value is null (e.g. "insufficient signal")
    }

    /// <summary>A device's link report from a source.</summary>
    public sealed class DeviceReport
    {
        public string DeviceId;
        public DeviceKind Kind;
        public string Label;
        public LinkState Link;
        public DateTime? LastTransmissionUtc;
        public double? SignalQuality;  // 0..1 (ring channels); null = not reported
    }

    /// <summary>What a source delivers at one instant.</summary>
    public sealed class SourceSample
    {
        public DateTime TimeUtc;
        public DataSource Provenance;
        public string ScenarioLabel;
        public readonly List<DeviceReport> Devices = new List<DeviceReport>();
        public readonly List<RawReading> Readings = new List<RawReading>();
    }

    /// <summary>A measurement ready for display: every field the brief requires travels with the value.</summary>
    public sealed class Measurement
    {
        public string Kind;
        public string Name;
        public string Unit;
        public double? Value;               // current value; null unless Status is Live or LowQuality
        public DateTime? TimestampUtc;      // time of the current value (or of the last value when Stale)
        public DataSource Source;
        public MeasurementStatus Status;
        public string DeviceId;
        public string PatientId;
        public string StatusNote;
        public double? LastValue;           // last value before it became stale/unavailable (history, not live)
        public DateTime? LastValueUtc;
        public int UsableChannels;
        public AlertLevel Alert;
        public string AlertText;
    }

    /// <summary>Device state for display.</summary>
    public sealed class DeviceStatus
    {
        public string DeviceId;
        public DeviceKind Kind;
        public string Label;
        public LinkState Link;
        public DateTime? LastTransmissionUtc;
        public double? SignalQuality;
        public string PatientId;
        public bool Usable;                 // connected AND (wrist unit, or ring with quality >= threshold)
    }

    public enum EventKind { DeviceLink, DataAvailability, Alert, Scenario, Record }

    public sealed class MonitorEvent
    {
        public DateTime TimeUtc;
        public EventKind Kind;
        public AlertLevel Level;
        public string Text;
        public string Source;               // SIMULATED / RECORDED / ... label of the data behind the event
    }

    /// <summary>One point of a trend line. Value null = a gap (missing / stale / disconnected period).</summary>
    public struct TrendPoint
    {
        public DateTime TimeUtc;
        public double? Value;
        public MeasurementStatus Status;
    }

    /// <summary>Times are stored in UTC and shown on the demo clock in IST (UTC+05:30).</summary>
    public static class DemoClock
    {
        public static readonly TimeSpan Offset = new TimeSpan(5, 30, 0);
        public const string Zone = "IST";
        public static DateTime Local(DateTime utc) => utc + Offset;
        public static string Fmt(DateTime utc) => Local(utc).ToString("HH:mm:ss") + " " + Zone;
        public static string FmtDate(DateTime utc) => Local(utc).ToString("dd MMM yyyy");
    }
}
