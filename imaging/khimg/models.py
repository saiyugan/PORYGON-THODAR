"""Model definitions.

Classifier: torchvision ResNet-18 (ImageNet weights) with a new final layer.
Because ResNet-18 ends in global average pooling + one linear layer, the
Grad-CAM map for the last convolutional block equals the classic CAM
(sum_k w_ck * A_k): the exported ONNX model therefore returns both the logits
and the last feature map, and the app computes the heatmap from the stored
final-layer weights without any gradient code.

Segmenter: a small U-Net (4 levels, 16 base channels).
"""
from __future__ import annotations

import torch
import torch.nn as nn
import torchvision


def build_classifier(n_classes: int, pretrained: bool = True) -> nn.Module:
    w = torchvision.models.ResNet18_Weights.DEFAULT if pretrained else None
    m = torchvision.models.resnet18(weights=w)
    m.fc = nn.Linear(m.fc.in_features, n_classes)
    return m


class ClassifierWithFeatures(nn.Module):
    """Returns (logits, last conv feature map) for CAM/Grad-CAM."""

    def __init__(self, m: nn.Module):
        super().__init__()
        self.m = m

    def forward(self, x):
        m = self.m
        x = m.maxpool(m.relu(m.bn1(m.conv1(x))))
        x = m.layer4(m.layer3(m.layer2(m.layer1(x))))
        logits = m.fc(torch.flatten(m.avgpool(x), 1))
        return logits, x


def cam(features: torch.Tensor, fc_weight: torch.Tensor, cls: int) -> torch.Tensor:
    """features: 1xCxhxw. Returns hxw map normalised to [0,1]."""
    w = fc_weight[cls].view(-1, 1, 1)
    c = torch.relu((features[0] * w).sum(0))
    return c / (c.max() + 1e-8)


def _block(i, o):
    return nn.Sequential(nn.Conv2d(i, o, 3, padding=1), nn.BatchNorm2d(o), nn.ReLU(inplace=True),
                         nn.Conv2d(o, o, 3, padding=1), nn.BatchNorm2d(o), nn.ReLU(inplace=True))


class UNet(nn.Module):
    def __init__(self, in_ch: int = 3, base: int = 16):
        super().__init__()
        c = [base, base * 2, base * 4, base * 8, base * 16]
        self.d = nn.ModuleList([_block(in_ch, c[0]), _block(c[0], c[1]), _block(c[1], c[2]), _block(c[2], c[3])])
        self.mid = _block(c[3], c[4])
        self.up = nn.ModuleList([nn.ConvTranspose2d(c[i + 1], c[i], 2, stride=2) for i in reversed(range(4))])
        self.u = nn.ModuleList([_block(c[i] * 2, c[i]) for i in reversed(range(4))])
        self.out = nn.Conv2d(c[0], 1, 1)
        self.pool = nn.MaxPool2d(2)

    def forward(self, x):
        skips = []
        for blk in self.d:
            x = blk(x)
            skips.append(x)
            x = self.pool(x)
        x = self.mid(x)
        for up, blk, s in zip(self.up, self.u, reversed(skips)):
            x = blk(torch.cat([up(x), s], 1))
        return self.out(x)
