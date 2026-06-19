using System;
using System.Diagnostics;
using System.Net.Sockets;
using System.Threading;
using System.Windows.Forms;

namespace OpenClawLauncher
{
    internal static class Program
    {
        private const int GatewayPort = 19001;
        private const string DashboardUrl = "http://127.0.0.1:19001/";

        private static int Main(string[] args)
        {
            try
            {
                // Verify openclaw exists in PATH.
                if (!IsOnPath("openclaw"))
                {
                    ShowMessage(
                        "OpenClaw not found.\n\nInstall it first:\n  npm install -g openclaw\n\nThen re-run this launcher.");
                    return 2;
                }

                // If the gateway port is already in use, just open the dashboard.
                if (IsPortOpen("127.0.0.1", GatewayPort, timeoutMs: 200))
                {
                    OpenBrowser(DashboardUrl);
                    return 0;
                }

                // Start gateway in a new window.
                // Use cmd.exe so this works consistently on Windows.
                var psi = new ProcessStartInfo
                {
                    FileName = "cmd.exe",
                    Arguments = "/c start \"OpenClaw Gateway\" openclaw --dev gateway run --port 19001 --auth none",
                    UseShellExecute = true,
                    CreateNoWindow = true,
                    WorkingDirectory = Environment.CurrentDirectory
                };
                Process.Start(psi);

                // Wait briefly for gateway to bind.
                var started = WaitForPort("127.0.0.1", GatewayPort, totalWaitMs: 15000);
                if (!started)
                {
                    ShowMessage(
                        "Started OpenClaw gateway, but it didn't become reachable in time.\n\n" +
                        "Try running this in CMD to see logs:\n" +
                        "  openclaw --dev gateway run --port 19001 --auth none");
                    return 3;
                }

                OpenBrowser(DashboardUrl);
                return 0;
            }
            catch (Exception ex)
            {
                ShowMessage("OpenClaw Launcher error:\n\n" + ex);
                return 1;
            }
        }

        private static bool IsOnPath(string exeName)
        {
            try
            {
                var psi = new ProcessStartInfo
                {
                    FileName = "where",
                    Arguments = exeName,
                    RedirectStandardOutput = true,
                    RedirectStandardError = true,
                    UseShellExecute = false,
                    CreateNoWindow = true
                };

                var p = Process.Start(psi);
                if (p == null) return false;
                try
                {
                    p.WaitForExit(2000);
                    return p.ExitCode == 0;
                }
                finally
                {
                    p.Dispose();
                }
            }
            catch
            {
                return false;
            }
        }

        private static bool IsPortOpen(string host, int port, int timeoutMs)
        {
            try
            {
                using (var client = new TcpClient())
                {
                    var ar = client.BeginConnect(host, port, null, null);
                    var ok = ar.AsyncWaitHandle.WaitOne(timeoutMs);
                    if (!ok) return false;
                    client.EndConnect(ar);
                    return true;
                }
            }
            catch
            {
                return false;
            }
        }

        private static bool WaitForPort(string host, int port, int totalWaitMs)
        {
            var start = Environment.TickCount;
            while (Environment.TickCount - start < totalWaitMs)
            {
                if (IsPortOpen(host, port, timeoutMs: 200)) return true;
                Thread.Sleep(250);
            }
            return false;
        }

        private static void OpenBrowser(string url)
        {
            var psi = new ProcessStartInfo
            {
                FileName = url,
                UseShellExecute = true
            };
            Process.Start(psi);
        }

        private static void ShowMessage(string message)
        {
            try
            {
                MessageBox.Show(
                    message,
                    "OpenClaw Launcher",
                    MessageBoxButtons.OK,
                    MessageBoxIcon.Information
                );
            }
            catch
            {
                // Fallback to console.
                Console.Error.WriteLine(message);
            }
        }
    }
}
