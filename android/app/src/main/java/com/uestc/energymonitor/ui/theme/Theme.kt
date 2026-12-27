package com.uestc.energymonitor.ui.theme

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.Immutable
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.graphics.Color
import com.uestc.energymonitor.R

val MintOk = Color(0xFF86E3BC)
val WarmAmber = Color(0xFFF4C49B)
val SoftCoral = Color(0xFFFF8A7A)
val LowBalanceText = Color(0xFFFFD4CC)

@Immutable
data class ScenicPalette(
    val key: String,
    val label: String,
    val drawableRes: Int,
    val topScrim: Color,
    val midScrim: Color,
    val bottomScrim: Color,
    val glassBg: Color,
    val glassStrongBg: Color,
    val glassBorder: Color,
    val primaryBtnBg: Color,
    val primaryBtnFg: Color,
    val ghostBtnBg: Color,
    val ghostBtnBorder: Color,
    val accent: Color,
    val chartStroke: Color,
    val navBg: Color,
    val dialogBg: Color,
)

val ForestPalette = ScenicPalette(
    key = "forest",
    label = "雾林晨光",
    drawableRes = R.drawable.bg_misty_forest,
    topScrim = Color(0x660B1612),
    midScrim = Color(0x2E0E1B16),
    bottomScrim = Color(0xB20A1410),
    glassBg = Color(0x22DAECE2),
    glassStrongBg = Color(0x36E2F2E9),
    glassBorder = Color(0x36EBF8F0),
    primaryBtnBg = Color(0xE0ECF6F0),
    primaryBtnFg = Color(0xFF13241D),
    ghostBtnBg = Color(0x2AD6EADF),
    ghostBtnBorder = Color(0x47EBF8F0),
    accent = Color(0xFF8FD3B6),
    chartStroke = Color(0xFF9DE0C3),
    navBg = Color(0xA60C1612),
    dialogBg = Color(0xFF15201B),
)

val MountainPalette = ScenicPalette(
    key = "mountain",
    label = "远山青岚",
    drawableRes = R.drawable.bg_blue_mountains,
    topScrim = Color(0x6B0C1522),
    midScrim = Color(0x330F1A2A),
    bottomScrim = Color(0xB80A111C),
    glassBg = Color(0x22D7E6F8),
    glassStrongBg = Color(0x38DCEBFC),
    glassBorder = Color(0x38E4F0FF),
    primaryBtnBg = Color(0xE0EBF3FC),
    primaryBtnFg = Color(0xFF132133),
    ghostBtnBg = Color(0x2AD2E4F8),
    ghostBtnBorder = Color(0x47E4F0FF),
    accent = Color(0xFF9BC3F2),
    chartStroke = Color(0xFFA7CEFA),
    navBg = Color(0xA80C131E),
    dialogBg = Color(0xFF151E2B),
)

val DuskPalette = ScenicPalette(
    key = "dusk",
    label = "暮色微光",
    drawableRes = R.drawable.bg_warm_dusk,
    topScrim = Color(0x611A110E),
    midScrim = Color(0x2E1C120F),
    bottomScrim = Color(0xB8120C0A),
    glassBg = Color(0x22F8E4D6),
    glassStrongBg = Color(0x36FAE8DA),
    glassBorder = Color(0x36FFEEE0),
    primaryBtnBg = Color(0xE0FCF2E9),
    primaryBtnFg = Color(0xFF2A1B16),
    ghostBtnBg = Color(0x2AF6E0D0),
    ghostBtnBorder = Color(0x47FFEEE0),
    accent = Color(0xFFF0BC92),
    chartStroke = Color(0xFFF4C49B),
    navBg = Color(0xAA160E0C),
    dialogBg = Color(0xFF211714),
)

val BUILTIN_SCENES = listOf(ForestPalette, MountainPalette, DuskPalette)

fun scenicPaletteFor(key: String): ScenicPalette = when (key) {
    "mountain" -> MountainPalette
    "dusk" -> DuskPalette
    else -> ForestPalette
}

val LocalScenicPalette = staticCompositionLocalOf { ForestPalette }

@Composable
fun UestcEnergyTheme(
    wallpaperPreset: String = "forest",
    content: @Composable () -> Unit,
) {
    val palette = scenicPaletteFor(wallpaperPreset)
    val colors = darkColorScheme(
        primary = palette.accent,
        onPrimary = palette.primaryBtnFg,
        primaryContainer = palette.glassStrongBg,
        onPrimaryContainer = Color.White,
        secondary = palette.accent,
        background = Color.Transparent,
        onBackground = Color.White,
        surface = palette.dialogBg,
        onSurface = Color.White,
        surfaceVariant = palette.glassBg,
        onSurfaceVariant = Color(0xB8FFFFFF),
        outline = palette.glassBorder,
        outlineVariant = Color(0x26FFFFFF),
        error = SoftCoral,
    )
    CompositionLocalProvider(LocalScenicPalette provides palette) {
        MaterialTheme(colorScheme = colors, content = content)
    }
}
