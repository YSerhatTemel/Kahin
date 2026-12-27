// Kâhin: minimal Unity board view for the core (a starting point for the real game).
//
// Written for Unity 6 but NOT compiled yet. Setup:
//   1. Copy the core into the project: csharp/sync-to-unity.ps1 -UnityProject <path>
//   2. Put this file anywhere under Assets/ (not inside Assets/Kahin/Kahin.Core).
//   3. Copy a level file (levels/L01.json) into Assets/; Unity imports it as a TextAsset.
//   4. Create an empty GameObject at (0, 0, 0), add BoardView, drag the level into "Level Json".
//   5. Use an orthographic camera (2D template default) and press Play.
// Press on a tile and drag toward a neighbour to swap. There is no animation yet: the
// board is redrawn after every move. GameState.WaveListener is the hook for animating waves.
using System.Collections.Generic;
using Kahin.Core;
using UnityEngine;
#if ENABLE_INPUT_SYSTEM
using UnityEngine.InputSystem;
#endif

namespace Kahin.UnitySample
{
    public class BoardView : MonoBehaviour
    {
        [SerializeField] TextAsset levelJson;
        [SerializeField] int seed = 1;
        [SerializeField] float cellSize = 1f;

        static readonly Color[] Palette =
        {
            new Color(0.90f, 0.26f, 0.24f),
            new Color(0.26f, 0.70f, 0.32f),
            new Color(0.25f, 0.47f, 0.92f),
            new Color(0.96f, 0.80f, 0.20f),
            new Color(0.64f, 0.36f, 0.86f),
            new Color(0.96f, 0.56f, 0.16f)
        };

        GameState state;
        Sprite square;
        readonly List<GameObject> drawn = new List<GameObject>();
        int dragFrom = -1;
        string lastMove = "";

        void Start()
        {
            LevelData level = JsonUtility.FromJson<LevelData>(levelJson.text);
            state = GameState.FromLevel(level, (ulong)seed);
            square = MakeSquareSprite();
            Redraw();
        }

        void Update()
        {
            if (state == null || state.Status != GameStatus.Playing) return;
            if (PointerPressed()) dragFrom = CellAtPointer();
            if (!PointerReleased() || dragFrom < 0) return;

            int from = dragFrom;
            dragFrom = -1;
            int to = CellAtPointer();
            if (to < 0 || to == from) return;

            // Keep the main direction of the drag and move one cell that way.
            int fx = state.X(from), fy = state.Y(from);
            int dx = state.X(to) - fx, dy = state.Y(to) - fy;
            if (Mathf.Abs(dx) >= Mathf.Abs(dy)) { dx = (int)Mathf.Sign(dx); dy = 0; }
            else { dy = (int)Mathf.Sign(dy); dx = 0; }
            int nx = fx + dx, ny = fy + dy;
            if (nx < 0 || ny < 0 || nx >= state.Width || ny >= state.Height) return;
            int target = state.Index(nx, ny);
            if (!state.IsValidMove(from, target)) return;

            MoveResult res = state.ApplyMove(from, target);
            lastMove = "waves " + res.Waves + ", tiles " + res.TilesCleared + ", specials " + res.SpecialsCreated;
            Redraw();
        }

        void OnGUI()
        {
            if (state == null) return;
            string goals = "";
            for (int k = 0; k < state.Goals.Length; k++)
            {
                Goal g = state.Goals[k];
                string label = g.Type == GoalType.Color ? "color " + g.Color : g.Type.ToString().ToLowerInvariant();
                goals += label + " " + Mathf.Min(state.Progress(k), g.Target) + "/" + g.Target + "    ";
            }
            GUI.Label(new Rect(10, 10, 1000, 22), "Moves left: " + state.MovesLeft + "    " + goals);
            GUI.Label(new Rect(10, 32, 1000, 22), state.Status + "    " + lastMove);
        }

        // ------------------------------------------------------------ drawing

        Vector3 CellCenter(int i)
        {
            float ox = -(state.Width - 1) * cellSize * 0.5f;
            float oy = (state.Height - 1) * cellSize * 0.5f;
            return transform.position + new Vector3(ox + state.X(i) * cellSize, oy - state.Y(i) * cellSize, 0f);
        }

        void Redraw()
        {
            foreach (GameObject go in drawn) Destroy(go);
            drawn.Clear();
            for (int i = 0; i < state.N; i++)
            {
                CellKind kind = state.Kinds[i];
                if (kind == CellKind.Void) continue;
                Draw(i, new Color(0.14f, 0.15f, 0.18f), 0.96f, 0.96f, 0);
                if (state.Ice[i] > 0)
                    Draw(i, new Color(0.75f, 0.90f, 1f, state.Ice[i] == 1 ? 0.45f : 0.85f), 0.96f, 0.96f, 1);
                if (kind == CellKind.Box)
                {
                    Draw(i, new Color(0.58f, 0.40f, 0.22f), 0.86f, 0.86f, 2);
                }
                else if (kind == CellKind.Stone)
                {
                    Draw(i, state.Hp[i] >= 2 ? new Color(0.42f, 0.43f, 0.48f) : new Color(0.66f, 0.67f, 0.72f), 0.86f, 0.86f, 2);
                }
                else if (kind == CellKind.Tile)
                {
                    SpecialKind s = state.Specials[i];
                    Color c = s == SpecialKind.ColorBomb ? Color.white : Palette[state.Colors[i]];
                    Draw(i, c, 0.74f, 0.74f, 3);
                    Color mark = new Color(0f, 0f, 0f, 0.55f);
                    if (s == SpecialKind.RocketH) Draw(i, mark, 0.70f, 0.18f, 4);
                    else if (s == SpecialKind.RocketV) Draw(i, mark, 0.18f, 0.70f, 4);
                    else if (s == SpecialKind.Bomb) Draw(i, mark, 0.36f, 0.36f, 4);
                    else if (s == SpecialKind.ColorBomb) Draw(i, new Color(0.2f, 0.2f, 0.2f, 0.8f), 0.24f, 0.24f, 4);
                }
            }
        }

        void Draw(int i, Color color, float sx, float sy, int order)
        {
            var go = new GameObject("cell " + i);
            go.transform.SetParent(transform, false);
            go.transform.position = CellCenter(i);
            go.transform.localScale = new Vector3(sx * cellSize, sy * cellSize, 1f);
            var sr = go.AddComponent<SpriteRenderer>();
            sr.sprite = square;
            sr.color = color;
            sr.sortingOrder = order;
            drawn.Add(go);
        }

        static Sprite MakeSquareSprite()
        {
            var tex = new Texture2D(4, 4);
            var pixels = new Color[16];
            for (int i = 0; i < pixels.Length; i++) pixels[i] = Color.white;
            tex.SetPixels(pixels);
            tex.Apply();
            tex.filterMode = FilterMode.Point;
            return Sprite.Create(tex, new Rect(0, 0, 4, 4), new Vector2(0.5f, 0.5f), 4f); // 1 world unit
        }

        // -------------------------------------------------------------- input

        int CellAtPointer()
        {
            Camera cam = Camera.main;
            if (cam == null) return -1;
            Vector3 p = PointerPosition();
            p.z = -cam.transform.position.z;
            Vector3 world = cam.ScreenToWorldPoint(p);
            float left = transform.position.x - state.Width * cellSize * 0.5f;
            float top = transform.position.y + state.Height * cellSize * 0.5f;
            int x = Mathf.FloorToInt((world.x - left) / cellSize);
            int y = Mathf.FloorToInt((top - world.y) / cellSize);
            if (x < 0 || y < 0 || x >= state.Width || y >= state.Height) return -1;
            return state.Index(x, y);
        }

        static bool PointerPressed()
        {
#if ENABLE_INPUT_SYSTEM
            return Pointer.current != null && Pointer.current.press.wasPressedThisFrame;
#else
            return Input.GetMouseButtonDown(0);
#endif
        }

        static bool PointerReleased()
        {
#if ENABLE_INPUT_SYSTEM
            return Pointer.current != null && Pointer.current.press.wasReleasedThisFrame;
#else
            return Input.GetMouseButtonUp(0);
#endif
        }

        static Vector3 PointerPosition()
        {
#if ENABLE_INPUT_SYSTEM
            return Pointer.current != null ? (Vector3)Pointer.current.position.ReadValue() : Vector3.zero;
#else
            return Input.mousePosition;
#endif
        }
    }
}
