"""Scan tiles: page thumbnail, one line of name, one line of date."""
from __future__ import annotations

from PySide6.QtCore import QRect, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QStyle, QStyledItemDelegate

from . import style

ROLE_PATH = Qt.ItemDataRole.UserRole
ROLE_DATE = Qt.ItemDataRole.UserRole + 1
TILE = QSize(158, 236)
PAD = 10
THUMB_H = 168


class TileDelegate(QStyledItemDelegate):
    def __init__(self, theme: style.Theme, parent=None):
        super().__init__(parent)
        self.t = theme
        self.tile = QSize(TILE)  # widened by the view to fill its rows

    def sizeHint(self, option, index):
        return self.tile

    def paint(self, p: QPainter, option, index):
        t = self.t
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(option.rect).adjusted(4, 4, -4, -4)
        hover = bool(option.state & QStyle.StateFlag.State_MouseOver)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)

        path = QPainterPath()
        path.addRoundedRect(r, 12, 12)
        p.fillPath(path, QColor(t.card))
        border = QColor(t.accent if (hover or selected) else t.card_border)
        p.setPen(QPen(border, 2 if selected else 1))
        p.drawPath(path)

        # thumbnail, fitted into the top area with a soft frame
        area = QRect(int(r.left()) + PAD, int(r.top()) + PAD, int(r.width()) - 2 * PAD, THUMB_H)
        icon = index.data(Qt.ItemDataRole.DecorationRole)
        if icon is not None:
            pm = icon.pixmap(QSize(area.width(), area.height()), p.device().devicePixelRatioF())
            sz = pm.deviceIndependentSize().toSize().scaled(area.size(), Qt.AspectRatioMode.KeepAspectRatio)
            target = QRect(0, 0, sz.width(), sz.height())
            target.moveCenter(area.center())
            p.fillRect(target.adjusted(-1, -1, 1, 1), QColor(t.card_border))
            p.drawPixmap(target, pm)

        # name (one line, elided) and date
        text_rect = QRect(int(r.left()) + PAD, area.bottom() + 9, int(r.width()) - 2 * PAD, 18)
        f = QFont(option.font)
        f.setWeight(QFont.Weight.DemiBold)
        p.setFont(f)
        p.setPen(QColor(t.text))
        name = p.fontMetrics().elidedText(index.data(Qt.ItemDataRole.DisplayRole) or "",
                                          Qt.TextElideMode.ElideRight, text_rect.width())
        p.drawText(text_rect, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter, name)
        f2 = QFont(option.font)
        f2.setPointSizeF(max(7.0, option.font.pointSizeF() - 1.5))
        p.setFont(f2)
        p.setPen(QColor(t.muted))
        p.drawText(text_rect.translated(0, 19), Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter,
                   index.data(ROLE_DATE) or "")
        p.restore()
