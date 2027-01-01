using System;
using System.Text;

namespace Kahin.Core
{
    /// <summary>
    /// SplitMix64 random numbers (docs/RULES.md §2). Bit-identical to python/kahin/rng.py,
    /// so a seed gives the same boards and refills in C# and in Python.
    /// </summary>
    public sealed class Rng
    {
        public ulong State;

        public Rng(ulong seed)
        {
            State = seed;
        }

        public ulong NextU64()
        {
            unchecked
            {
                State += 0x9E3779B97F4A7C15UL;
                ulong z = State;
                z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9UL;
                z = (z ^ (z >> 27)) * 0x94D049BB133111EBUL;
                return z ^ (z >> 31);
            }
        }

        /// <summary>A number in [0, n). Uses the high 32 bits, like the Python version.</summary>
        public int NextInt(int n)
        {
            if (n <= 0) throw new ArgumentOutOfRangeException(nameof(n), "n must be positive");
            return (int)((uint)(NextU64() >> 32) % (uint)n);
        }

        public Rng Clone()
        {
            return new Rng(State);
        }
    }

    public static class Seeds
    {
        /// <summary>FNV-1a 64-bit hash of the UTF-8 bytes of a string.</summary>
        public static ulong Fnv1a64(string text)
        {
            unchecked
            {
                ulong h = 0xCBF29CE484222325UL;
                byte[] bytes = Encoding.UTF8.GetBytes(text);
                for (int i = 0; i < bytes.Length; i++)
                {
                    h ^= bytes[i];
                    h *= 0x100000001B3UL;
                }
                return h;
            }
        }

        /// <summary>Seed for run k of a series identified by baseSeed.</summary>
        public static ulong Derive(ulong baseSeed, long k)
        {
            unchecked
            {
                return new Rng(baseSeed ^ ((ulong)k * 0xD1B54A32D192ED03UL)).NextU64();
            }
        }
    }
}
