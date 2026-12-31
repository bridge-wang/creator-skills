// FreeType compositor for the practical cover. One process, one RGBA frame.
// Coordinates are the centers of visible glyphs, not baselines or advance widths.
#include <ft2build.h>
#include FT_FREETYPE_H
#include FT_MULTIPLE_MASTERS_H
#include FT_STROKER_H
#include FT_OUTLINE_H
#include <algorithm>
#include <cstdio>
#include <iostream>
#include <stdexcept>
#include <string>
#include <vector>

namespace {
using namespace std;
unsigned char rgba[1920][1920][4];
FT_Library library;
FT_Face face;
int width, height;

void check(int error) {
    if (error) throw runtime_error("FreeType error " + to_string(error));
}

struct Glyph {
    FT_Glyph image;
    int x;
};

struct Row {
    vector<Glyph> glyphs;
    int l = 100000, r = 0, t = 0, b = 0;
    ~Row() { for (auto g : glyphs) FT_Done_Glyph(g.image); }

    // Unicode scalar values arrive as decimal ASCII, without reserved markup.
    Row(const vector<int>& chars, int size) {
        check(FT_Set_Pixel_Sizes(face, 0, size));
        int x = 0;
        for (int c : chars) {
            if (c == 32) { x += size * .24; continue; }
            if (!FT_Get_Char_Index(face, c))
                throw runtime_error("Unsupported title character, code point " + to_string(c));
            check(FT_Load_Char(face, c, FT_LOAD_NO_HINTING));
            check(FT_Outline_Embolden(&face->glyph->outline, size * 64 * .016));
            FT_Glyph g;
            check(FT_Get_Glyph(face->glyph, &g));
            FT_BBox box;
            FT_Glyph_Get_CBox(g, FT_GLYPH_BBOX_PIXELS, &box);
            l = min(l, x + int(box.xMin)); r = max(r, x + int(box.xMax));
            t = max(t, int(box.yMax)); b = min(b, int(box.yMin));
            glyphs.push_back({g, x});
            x += (face->glyph->advance.x + 32) / 64 + (c > 127 ? size * .033 : size * .013);
        }
        if (r <= l || t <= b) throw runtime_error("Empty title row");
    }
};

void line(int index, int cx, int cy, int maxWidth, int maxHeight,
          int cap, int border, const vector<int>& chars) {
    // Only change point size. Never rescale the rendered glyphs.
    for (int size = cap; size >= 42; --size) {
        Row row(chars, size);
        int stroke = max(2, int(border * double(size) / cap + .5));
        if (row.r - row.l + 3 * stroke > maxWidth ||
            row.t - row.b + 3 * stroke > maxHeight) continue;
        int ox = cx - (row.r - row.l) / 2 - row.l;
        int oy = cy + (row.t + row.b) / 2;
        FT_Stroker st;
        check(FT_Stroker_New(library, &st));
        FT_Stroker_Set(st, stroke * 64, FT_STROKER_LINECAP_ROUND, FT_STROKER_LINEJOIN_ROUND, 0);
        int left = width, right = 0, top = height, bottom = 0;
        for (int pass = -1; pass <= 1; ++pass) {
            int rgb = pass == 1 ? (index ? 0xffffff : 0xffe51b) : 0x030303;
            for (auto letter : row.glyphs) {
                FT_Glyph g;
                check(FT_Glyph_Copy(letter.image, &g));
                if (pass <= 0) check(FT_Glyph_StrokeBorder(&g, st, 0, 1));
                check(FT_Glyph_To_Bitmap(&g, FT_RENDER_MODE_NORMAL, nullptr, 1));
                auto bmp = reinterpret_cast<FT_BitmapGlyph>(g);
                for (int y = 0; y < (int)bmp->bitmap.rows; ++y) {
                    for (int i = 0; i < (int)bmp->bitmap.width; ++i) {
                        int u = ox + letter.x + bmp->left + i, v = oy - bmp->top + y;
                        int a = bmp->bitmap.buffer[y * bmp->bitmap.pitch + i];
                        if (pass < 0) { u += stroke * .48; v += stroke * .9; a *= .93; }
                        if (!a) continue;
                        if (u < 0 || u >= width || v < 0 || v >= height)
                            throw runtime_error("Title out of bounds");
                        left = min(left, u); top = min(top, v);
                        right = max(right, u + 1); bottom = max(bottom, v + 1);
                        auto p = rgba[v][u];
                        int old = p[3] * (255-a) / 255;
                        for (int ch = 0; ch < 3; ++ch)
                            p[ch] = (((rgb >> (16-8*ch)) & 255)*a + p[ch]*old) / (a+old);
                        p[3] = a + old;
                    }
                }
                FT_Done_Glyph(g);
            }
        }
        FT_Stroker_Done(st);
        cerr << size << ' ' << left << ' ' << top << ' ' << right << ' ' << bottom << '\n';
        return;
    }
    throw runtime_error("Line too long: use a semantic break or request a shorter title");
}
} // namespace

int main(int argc, char** argv) try {
    if (argc != 2 || !(cin >> width >> height) || min(width, height) <= 0 ||
        max(width, height) > 1920) return 2;
    check(FT_Init_FreeType(&library));
    check(FT_New_Face(library, argv[1], 0, &face));
    FT_Fixed weight = 900 * 65536;
    check(FT_Set_Var_Design_Coordinates(face, 1, &weight));
    int cx, cy, w, h, size, border, n, count = 0;
    while (cin >> cx >> cy >> w >> h >> size >> border >> n) {
        if (++count > 4 || n < 1 || n > 120 || size < 42 || size > 600 ||
            border < 1 || border > 30) return 2;
        vector<int> chars(n);
        for (int& c : chars) if (!(cin >> c)) return 2;
        line(count - 1, cx, cy, w, h, size, border, chars);
    }
    FT_Done_Face(face);
    FT_Done_FreeType(library);
    if (!count) return 2;
    for (int y = 0; y < height; ++y)
        if (fwrite(rgba[y], 4, width, stdout) != size_t(width)) return 2;
    return 0;
} catch (const std::exception& e) {
    std::cerr << e.what() << '\n';
    return 2;
}
