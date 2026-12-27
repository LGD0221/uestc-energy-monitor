package com.uestc.energymonitor.ui.components

import android.graphics.BitmapFactory
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import com.uestc.energymonitor.ui.theme.LocalScenicPalette
import java.io.File

@Composable
fun ScenicBackdrop(
    wallpaperPreset: String,
    customWallpaperPath: String,
    modifier: Modifier = Modifier,
) {
    val palette = LocalScenicPalette.current
    val customBitmap = remember(wallpaperPreset, customWallpaperPath) {
        if (wallpaperPreset == "custom" && customWallpaperPath.isNotBlank()) {
            val f = File(customWallpaperPath)
            if (f.exists()) runCatching { BitmapFactory.decodeFile(f.absolutePath)?.asImageBitmap() }.getOrNull()
            else null
        } else null
    }

    Box(modifier = modifier.fillMaxSize()) {
        if (customBitmap != null) {
            Image(
                bitmap = customBitmap,
                contentDescription = null,
                contentScale = ContentScale.Crop,
                modifier = Modifier.fillMaxSize(),
            )
        } else {
            Image(
                painter = painterResource(id = palette.drawableRes),
                contentDescription = null,
                contentScale = ContentScale.Crop,
                modifier = Modifier.fillMaxSize(),
            )
        }
        Box(
            modifier = Modifier
                .fillMaxSize()
                .background(
                    Brush.verticalGradient(
                        0.0f to palette.topScrim,
                        0.40f to palette.midScrim,
                        1.0f to palette.bottomScrim,
                    )
                ),
        )
    }
}

@Composable
fun GlassCard(
    modifier: Modifier = Modifier,
    cornerRadius: Dp = 24.dp,
    padding: Dp = 16.dp,
    content: @Composable ColumnScope.() -> Unit,
) {
    val palette = LocalScenicPalette.current
    val shape = RoundedCornerShape(cornerRadius)
    Column(
        modifier = modifier
            .fillMaxWidth()
            .clip(shape)
            .background(palette.glassBg)
            .border(0.9.dp, palette.glassBorder, shape)
            .padding(padding),
        content = content,
    )
}

@Composable
fun GlassPill(
    modifier: Modifier = Modifier,
    onClick: (() -> Unit)? = null,
    content: @Composable RowScope.() -> Unit,
) {
    val palette = LocalScenicPalette.current
    val shape = RoundedCornerShape(999.dp)
    val baseMod = modifier
        .clip(shape)
        .background(palette.glassStrongBg)
        .border(0.8.dp, palette.glassBorder, shape)
        .let { if (onClick != null) it.clickable(onClick = onClick) else it }
        .padding(horizontal = 14.dp, vertical = 7.dp)
    Row(
        modifier = baseMod,
        verticalAlignment = Alignment.CenterVertically,
        content = content,
    )
}

@Composable
fun GlassPrimaryButton(
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    enabled: Boolean = true,
    content: @Composable RowScope.() -> Unit,
) {
    val palette = LocalScenicPalette.current
    Button(
        onClick = onClick,
        enabled = enabled,
        shape = RoundedCornerShape(999.dp),
        colors = ButtonDefaults.buttonColors(
            containerColor = palette.primaryBtnBg,
            contentColor = palette.primaryBtnFg,
            disabledContainerColor = palette.primaryBtnBg.copy(alpha = 0.5f),
            disabledContentColor = palette.primaryBtnFg.copy(alpha = 0.6f),
        ),
        contentPadding = PaddingValues(vertical = 13.dp, horizontal = 18.dp),
        modifier = modifier,
        content = content,
    )
}

@Composable
fun GlassGhostButton(
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    enabled: Boolean = true,
    content: @Composable RowScope.() -> Unit,
) {
    val palette = LocalScenicPalette.current
    OutlinedButton(
        onClick = onClick,
        enabled = enabled,
        shape = RoundedCornerShape(999.dp),
        colors = ButtonDefaults.outlinedButtonColors(
            containerColor = palette.ghostBtnBg,
            contentColor = Color.White,
        ),
        border = BorderStroke(0.9.dp, palette.ghostBtnBorder),
        contentPadding = PaddingValues(vertical = 13.dp, horizontal = 18.dp),
        modifier = modifier,
        content = content,
    )
}

@Composable
fun GlassSelectableChip(
    label: String,
    selected: Boolean,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val palette = LocalScenicPalette.current
    val shape = RoundedCornerShape(999.dp)
    Surface(
        onClick = onClick,
        shape = shape,
        color = if (selected) palette.primaryBtnBg else palette.glassBg,
        border = BorderStroke(0.8.dp, if (selected) Color.Transparent else palette.glassBorder),
        modifier = modifier,
    ) {
        Text(
            text = label,
            color = if (selected) palette.primaryBtnFg else Color.White.copy(alpha = 0.85f),
            style = MaterialTheme.typography.labelMedium,
            fontWeight = if (selected) FontWeight.SemiBold else FontWeight.Normal,
            modifier = Modifier.padding(horizontal = 13.dp, vertical = 7.dp),
        )
    }
}
