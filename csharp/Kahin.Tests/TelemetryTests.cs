using System;
using System.Globalization;
using System.IO;
using System.Text.Json;
using Kahin.Core;
using Xunit;

namespace Kahin.Tests
{
    /// <summary>
    /// Playtest records (docs/TELEMETRY.md). data/browser-playtest.jsonl was exported by the
    /// browser playtest page (web/test-playtest.js, kept in python/tests/data): JavaScript
    /// wrote it, and Python and C# must both replay every attempt to the logged result.
    /// </summary>
    public class TelemetryTests
    {
        [Fact]
        public void BrowserRecordsReplayInCSharp()
        {
            string path = Path.Combine(AppContext.BaseDirectory, "data", "browser-playtest.jsonl");
            int replayed = 0;
            foreach (string line in File.ReadAllLines(path))
            {
                if (line.Trim().Length == 0) continue;
                using (JsonDocument doc = JsonDocument.Parse(line))
                {
                    JsonElement r = doc.RootElement;
                    string result = r.GetProperty("result").GetString();
                    if (result == "quit") continue;
                    string level = r.GetProperty("level").GetString();
                    ulong seed = ulong.Parse(r.GetProperty("seed").GetString(), CultureInfo.InvariantCulture);
                    GameState st = GameState.FromLevel(TestData.LevelById(level), seed);
                    int k = 0;
                    foreach (JsonElement m in r.GetProperty("moves").EnumerateArray())
                    {
                        int a = m[0].GetInt32(), b = m[1].GetInt32();
                        Assert.True(st.Status == GameStatus.Playing && st.IsValidMove(a, b),
                            level + " seed " + seed + ": move " + k + " (" + a + "," + b + ") does not replay");
                        st.ApplyMove(a, b);
                        k++;
                    }
                    Assert.Equal(result, AttemptRecord.StatusName(st.Status));
                    Assert.Equal(r.GetProperty("movesLeft").GetInt32(), st.MovesLeft);
                    replayed++;
                }
            }
            Assert.True(replayed >= 3, "expected at least 3 finished attempts in the browser records");
        }

        [Fact]
        public void RecorderWritesTheTelemetryFormat()
        {
            LevelData level = TestData.LevelById("L01");
            var recorder = new AttemptRecorder();
            GameState st = recorder.Begin(level, "p-test", "s-test", 1, 12345UL, "csharp-test");
            int played = 0;
            for (int a = 0; a < level.width * level.height && played < 5; a++)
            {
                foreach (int b in new[] { a + 1, a + level.width })
                {
                    if (played >= 5 || st.Status != GameStatus.Playing) break;
                    bool neighbour = b == a + level.width ? b < level.width * level.height : b % level.width != 0;
                    if (!neighbour || !st.IsValidMove(a, b)) continue;
                    st.ApplyMove(a, b);
                    recorder.Played(st, a, b);
                    played++;
                }
            }
            Assert.True(played > 0, "no valid move found on L01");
            AttemptRecord rec = recorder.End(st, quit: true);

            using (JsonDocument doc = JsonDocument.Parse(rec.ToJsonLine()))
            {
                JsonElement r = doc.RootElement;
                Assert.Equal(1, r.GetProperty("v").GetInt32());
                Assert.Equal("L01", r.GetProperty("level").GetString());
                Assert.Equal("12345", r.GetProperty("seed").GetString());
                Assert.Equal("quit", r.GetProperty("result").GetString());
                Assert.Equal(played, r.GetProperty("moves").GetArrayLength());
                Assert.Equal(st.MovesLeft, r.GetProperty("movesLeft").GetInt32());

                // the logged moves rebuild the same board from the seed alone
                GameState again = GameState.FromLevel(level, ulong.Parse(r.GetProperty("seed").GetString(), CultureInfo.InvariantCulture));
                foreach (JsonElement m in r.GetProperty("moves").EnumerateArray()) again.ApplyMove(m[0].GetInt32(), m[1].GetInt32());
                Assert.Equal(st.Snapshot(), again.Snapshot());
            }
        }
    }
}
