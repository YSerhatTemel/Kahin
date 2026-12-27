using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.Json;
using Kahin.Core;
using Xunit.Sdk;

namespace Kahin.Tests
{
    /// <summary>Loads the golden files and levels copied next to the test assembly.</summary>
    static class TestData
    {
        static readonly JsonSerializerOptions JsonOptions = new JsonSerializerOptions
        {
            IncludeFields = true,
            PropertyNameCaseInsensitive = true
        };

        static readonly Lazy<JsonDocument> scenarios = new Lazy<JsonDocument>(() => LoadGolden("scenarios.json"));
        static readonly Lazy<JsonDocument> replays = new Lazy<JsonDocument>(() => LoadGolden("replays.json"));
        static readonly Lazy<JsonDocument> agents = new Lazy<JsonDocument>(() => LoadGolden("agents.json"));

        public static JsonElement Scenarios => scenarios.Value.RootElement.GetProperty("scenarios");
        public static JsonElement Replays => replays.Value.RootElement.GetProperty("games");
        public static JsonElement AgentGames => agents.Value.RootElement.GetProperty("games");

        static JsonDocument LoadGolden(string name)
        {
            string path = Path.Combine(AppContext.BaseDirectory, "golden", name);
            return JsonDocument.Parse(File.ReadAllText(path));
        }

        public static string LevelsDir => Path.Combine(AppContext.BaseDirectory, "levels");

        public static LevelData LevelFromJson(string json)
        {
            return JsonSerializer.Deserialize<LevelData>(json, JsonOptions);
        }

        public static LevelData LevelById(string id)
        {
            return LevelFromJson(File.ReadAllText(Path.Combine(LevelsDir, id + ".json")));
        }

        public static IEnumerable<LevelData> AllLevels()
        {
            return Directory.GetFiles(LevelsDir, "*.json")
                            .OrderBy(p => p, StringComparer.Ordinal)
                            .Select(p => LevelFromJson(File.ReadAllText(p)));
        }

        public static GoalData[] Goals(JsonElement array)
        {
            var list = new List<GoalData>();
            foreach (JsonElement g in array.EnumerateArray())
            {
                JsonElement v;
                int color = g.TryGetProperty("color", out v) ? v.GetInt32() : -1;
                int count = g.TryGetProperty("count", out v) ? v.GetInt32() : 0;
                list.Add(new GoalData(g.GetProperty("type").GetString(), color, count));
            }
            return list.ToArray();
        }

        public static int[] Ints(JsonElement array)
        {
            return array.EnumerateArray().Select(e => e.GetInt32()).ToArray();
        }

        /// <summary>Fails with a message that says where the two implementations part ways.</summary>
        public static void Same(string where, string expected, string actual)
        {
            if (expected != actual)
            {
                throw new XunitException(where + "\n  expected (Python): " + expected + "\n  actual   (C#):     " + actual);
            }
        }

        public static void Same(string where, int[] expected, int[] actual)
        {
            Same(where, string.Join(",", expected), string.Join(",", actual));
        }
    }
}
