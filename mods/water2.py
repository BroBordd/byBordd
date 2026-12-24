# ba_meta require api 9
# Pool tile texture from evanw/webgl-water, Copyright 2011 Evan Wallace, MIT License.
from __future__ import annotations

import base64
import math
import os
import random
import struct
import time
import zlib
from types import SimpleNamespace
from typing import Any, override

import babase
import bascenev1 as bs
from bascenev1lib.gameutils import SharedObjects

N = 16
SIZE = 8.8
TILE = SIZE / N
DEPTH = 0.5
STEP = 0.05
K = 6
HZ = 30.0
G = 9.8
AUTO = False
HALF_X, HALF_Z = 10.0, 8.0
GAIN = 2.2
SHADE = 1.0
COLOR = (0.55, 0.85, 1.1)

SPLASH_OGG = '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'


POOL_TILES = 'eNo1uwd3HFmaJfaHpquqe6Q9Z6XZ7i6S8EACoIF3JKu650j6F1pzdLQrTZ/Z0fRMlyWLoIEh0kRmRmZ4731EegtHgKyamune3lmNjo7uyz5KJhJgZmTEe5+5373vffGTT+/OTE9NT+FldmZ65s5H9+anZ6dnZmenZ2dn5qfv/Nmd6ampe9PTM9N3703dm/r5n03fu4c37t2dmpq5O3vv5x//8s7c1MzU3ekpvDUz9W/+DGfC2eZmZuZnpmbn//Un+O70zMzszOz03PTczP/w8dTc3dmZu3hjBt+f+vmnbKTqpqZZuqGrRlDJ5SWGF1meY3ieoY3Xs04vaTWarayRNVrZeW26KlI0XavWa9Vqraj/bq0xaHQarWaz1Wo3k8vCYqvTII9mo9nsZFcvVxqNOIyjKEniOIwG320HlmuZlmUapmHpyeGdpGXavusGvmv5Zk/b4n1JEQVFEmVJFlxmYXjT7Xc6/e5w1Gm3frCWLJXleKYuCozMVcM3T27P+4Nhtz/stfuXvR+NlR+ve/1+r9Mb9NuDxj/WNz4MG812q9tqpZ1u/E/UZyMMxwvDwHX90OvXpjSnxrMiL8icJPGBtFYVSnmKpoplqlgqycXFLLOjKPQd37U9ZyguspU8VTrLF0uFfPFMer7Xbzhh5AWR73iRN+RXRonv4e/Q923Pui6sj13VNgzHNA3XUgdvn8Q6psYLoogn3yhNmwGryJpk6Ioiy7G4xqhUHaatVSsVhjapxW7Hi+Ms9IIwSJ2RsiDR+UKeqpbeFsqVvPJib9BLsijFh+048S+03FUrCMMkxTt+4t+W164z1/NcJwpsL3IuCk9T3TA0TZFVVZGEZhHXlyRNlwxJVQUx4tc5jeaqFZqu1uo0pZcW2l0v8qMgilNM81JbFOuFQhHXporFcl5+cTBoeVkQxmkcpYl7qeQuul4YZGmcwc7uDbU+Tl3fCWC/wPPs8/yTVJcEXceUNdUQs9K07vCyjCHJqqHynrBeVyv1Cl2rVCpVpqRV59s9zNzBCMIwDi+VRaFWqFaKpXK5RFXy0nf7w5aXhnGcxH6YRFfi6lXLTdMo8EM/jqOb0qNxbLi+67huFLjmOP800TVZ0/Ei6yaflO4ZPi+piixJMADnixuMVqXpMonwap2Sy4udbuAmcRhGYdBMxsqSWCuUcGmqVClTBf3FwagfR0mEiIIB4ith5bIZZjEu7XvwyrvC+mVCDO/4Dh7WJa6vqaok6bosKiobF6cNT1Q0XZYMxLsYiut1uVKuVupMlalVCwq10G57fhJj9mGaBhca5l+kSqVSvkhRlaL63f55L8oSL2rEKX5dSMuXnSSN8IwwCvtdaeMycjwf4Q4XuOZF4XHTwnRVWVYRBHxamDZ9QeYl2ESSZDnk1mtytcJU8agwXF6uLHU6bhxEsCgCANdfEGuI/2KlWKHL1JnyfG/cDqIkxAFRGPsX0splK4yzJEAIJol3U1y7DAwPARhECEPzovg0MVVdhvURhLrQKE7ZnqQInKYIAvLe4dfrSpmu02WMoVwrqYj/fgDfe27agJkvcX02D+dX4f5y4Uw+3Bt0wigKktRHePjvhJWLdgiwISkLwLnNb1ylLsyP9MGLfXH2WUtXNEOTVF2UNKWJ/LN5FaaXeVGTxJBfo8VyrVItwP0IQr2y2Gr7GUIfEBaG3rm8yLOls7NSqVwqIQqRf8NBkmZBowUTpP61tHre9Hw/CDCoJPauz9auQgvoALRBENqXp08SC5kHcIPTJSkpTRuwv6ooEmavySG/zkh5ulops7VKvXqmVBbbPS8k7iQp6I4xf6ZQKlKwQKVazasvDi46cRROBhgk4bV0/6rlh6EPG8RJ4t+U1s5TixgfEej56jj/JMPcVVxR1lSdS4r3dIcYX0FQcAITiA+qQqFCkxCkYQS+uNjMDN9HNiH+E6enzvN0oVA4K5zlz0pnp9K3+/2O7QVxgGP8xB4h/hsuEhax4CHibgqPRoHluL5neaFtWIOzp5nE85iuDH+LUlS4F/W9BBkW+Vni+GNrXfPhF1VHdKiaFPOL4w+D4XA0GI9H41Hv9/a8b3GqwMmKiq8z4fHBh5vxYDQaXwzH4/Pef7FWfrztD8fn4/PB8HzU/6/0+o/jNspHu9vpdbut/1J7et7E6AJioyS2z2u/LEgcL7DkyYm8dbT0kskXEGBFqnhWyvMvprXEdRG6/sSDzbfTb4unZ29P3569zZ8U3zL/+ZEVA/c9zNDDUY3TOS8NCPiQnIvt/nergW05tmO7jmFaevPLTRJ4siTgKUi889VPHm1vb+1u7+7ubG/v7m8//Onqo4319fXN9bX1jY21rYWP1g929vDp7t7+zu7u/son9/Hpxsaj9Y01fL65+NOtg72Dg92D/Z39g4O9xyufrG9urW9sbW9sbG5sbews/PTR5trG5ubGxhZ5f3vmo0cP19bx1vqjtfW1tbWZu9ogSZqNLEnxEg2lB3QAJAY+ahoIQVCc0jLb9z0b7gw8p3U2Y8Kflu0imG3bbL7a8rpZlmaNpJFljcaYukuz5SqJ3WqVrpS0v54SmQpqWY3GK13W/2qtXq9U6XoNAFutUvLfzQ1uu91BrzfoDXv91j+ke3bHC53QsXzY1Bpq890Rzt5qd7K00UxulNywkyATsyQkSf6OPfjwrtcfDsjPYNj/gzkbGIwssKIISJe5xvOlTGcEQZSQ3qLCJof7kcwroigh+jjE3/FMs20SsHD9KPHdobUpuQKLEzCIClm2xYUwNk3Ttiwd7lM7dK7hq7Imolrbiq62K48HTeQdwRcAkDfSp5VqkSpQlVK1XCjm9b9ftkqlAooVEqpEUeoX6wZdLJbOqGIeIFqWDu+1ek6apglBsDjue1uaJ/EEikVAlBwK81HiOpapm4SAWG12pRkZlu14umbrttyiDwbdAECH+gvI8W/4GYOpoDRVCHqVC/aXObterJWpWr2GIRXNr7c1plipluoVlPBy0Xg13+r5wE5UUBQN98LdVHxB5RRZQUHWJE9YjEL42fJI9XLMHrOUuDL4GxijYRl6t/xk0ElR+xN4AyXySprWeMyzXCkVy/Uq5Xy1YqGUV8tlGj+VkvXVjsyUKLpcA4IV6YL2YjobBhlqd5pgCM7A35ZtAQAFBgj/qSG7FMWaYduebTuOa/X4xRh8CtTRQA33lbRyMOwiHACPGSqke6POKPUSkrdaLhbhBO3vcxZfAZ0olapUrUoZX26bTLkMfofxUOWS/nKmAXwNgK0xwskfu9uqJyB2ZBlBovEO8b9m2i4ubzm60WeWs8AmmeyoAHClWX48bPkofmGa4RTBlTSnonAAm6ky4JMy/g72L/xpsnSpXLG+3NZxfVJhSlVS31/ea/b8KG4kKK9Z7PTdHcVB7KIYS/glBPximpmGh2SzEABWl1lu+Iqmgj3rmikr3crjYRNwlmHwQZylt9KMXirWinnQpwpVqThf5iwWVLYC55OE9L7a1aukeJAXqlJQDu+2+1GcRUmGCAq9kb+tubwoyLAAuX4qzqWJbgK8bMc0fLvD5RqubKqwhqGaptyuPh6i/vhNRCAyMriUZhQOtRkeLxXpat76KudwJapWK5VrNbr81vpyV6fxIU2Cr1xB/E23+36Q+H7kg2P558GW7gkKJ8IBJH8DcSFuusg9w/cM0zH6/HLD0zEa3TY11VK6NfCPCIgQE32RWOfqtAp8KRaqhMHVisZXyx6Ha1dKNVLP8u6XWyqDa4M7FSpl8NfD2VbPA71E8qJm+yNvW3NEUg4JKQQfYZfTTPds0EcDmkXtc7nMVUDnHVM1gI+dyuMR+FYDviegFF6rs8ivElUC1tWr5Yr9Rc4DHhKLUyBMZeebXY0vFsCeAAj5SlE5nGr1QZ+QvZh+4I+9TS0EE5AnFlDBB+bi1PItcGfEgKV3hcWmqzhEPxH5pLSpx/1+lhD34/qpf6XNmCzKN0VVqXqtfGZ+sezUK5MEZGiqVjC/2p3kf40uVRChlPFyNmyDnAUhOELgmAN7T7RYgYX6kwROrLnsfBToNtQaANDShRazkjqipugaSBR4bFLdGzXAd4DVJImMS/muWDmDMkKslwsUrp9zqFNClQlhL5waX2zLpQl5x4Mq5PVXs+P33XG/PxyNzvuj4Q/JvtcPfBtgEpBHz1jsXGSddhPFqdXtZD+oy/A3qVaNFlh/eCM8vbrtn49Gw+H5+Xg0/L214BsAd1lRCIAJzWerickrkwEjpvnm4U4MnSUS7iFzguCf/FJo2KjuAZmE57SZFUoTeV4i8kwQGOfkHuNppolw103b1OM3U6KlEKWGc2qq7B2umVmIAIbgAOfxeiefgpVTeIAeUtUz8TczQNoCsAic7W3hTPiPD8p0sQwFUSAGOOP/5idT8wvzswsL8/MLS3OLc/c+vjM/tzi/MIv/L8zNz3760cL80hL+XlzCz/zSnU/mlpZyudzS0tLi4lJu+Zcfz87Pzc/P4Rxz+Hzhzkd3Z2dniOSfnp6am7r3cxy/soBvLOJri8u5X3w8PT2L59T0zN3pe3Pz/+aOnEEaEHUJ1mq1649YzwDWGJitZRlxddruQUwmKPBR2owHlYXmuNnttju9Nl6b78vrVmIBmV3CcFyz9faeAn4DMovolVQx/NvceRdHdrrkO93s/dG6jOLKwf48x/OC+/VU0kf98qMs8KGiR+aW2zCRbggo13atprLYu4gbhFuQCIjf68vvr7rQ9z0U+8Eg+0dzt9n0bT82baIv3VFtPnYn0AkSA4HVebH2T+POAORv0O0OO63fVw9cTUB6CZIA2cn7x1NuBO2N2IYglaVM3lAdTgYl5BEBbN1B/WsC/iwATmDrco/LQe/C114UeVFgXkp7volCrcoAA1USMmoe9aaOaguCU69Xg6/X3iUOggvJBfnsvSsC/0GO6An81ijj1ZQT6sR2mk4wvaVuGa6gK4hAKAKRB/4lbdfx3NAn9rAH3Mp52w+zNEgS1KzgStmHqjYNwCH0nKp06HmLrXF1lsEIeJaOvlj70IYyBbyjwkbRbXVPZynwL5qmcVBZfzntRioIHcDU1EwtFTF/QQf0qbi+KvnCUtryLNuGhHI8z+rzq8g/FHvobUKjL5Q934OWMw2SEAQPZ02xxtYxdbzQlezr9dtmCKoWZ/hGFLyj9hSWBhjQkJj1OmW8mfFjCHFdw+R1XF/eAv8nCUYYsiZ73CJYCaHWINHIzz67Mu6g0EdZBo0Jvanu+S5SXVV12F+XGuU5W65zLMPQDINxRF9tfGhNlCsQBfrwmtrT66h+cA4NkVO2XsP+qqXrtqEbmHSmbCmOjJnLIm8oouDzi5AlJBhdUGDYn1+96Aawf4qYDBvetbwTODoGrNoqBiE36AVbqHM0w9I0x3J17+vNDw0/i4jx40bkvKN3VbZaAR5WaAYCznx9z4tVQzMdkBxDVdqYP+wpwviSpkrQY7k4M12AE1ICRRfXH3dQ65CKXhRmPq4fehJZPjEIHMmt6rzNwfQMy9B1hqadL9duGz6uTRhKI/Zu6T2Dq4B/kfUdul42X025MaQWnK8j5eWGsqW70KEIfvyofMAtpW3DRXVwnNCLnD63MmoF4GoZ1A0g4528F/oy1Jqhgw2pWqM8b/NkbRAZUK7xdfvLRzcp5G+E+opHcFPettkSGECdZiAACubLe04L17ZQTHXDkWIN+o8Tif9FAtKxsJg0bc+3XEhq27MQ/+OmDzkMXyKoolt5P3IA9pArpgEPNMtzlojoq9UYBgy+Fnz18F0T9DKImuBHSXCD+GdQ+VAfMT7M/820lyD0THJ9y1QayoYRCBDoGjQoUiAUlrLMIkt5QEfb1Qf8yjniKQqI+kjS4J2yF9pIf0uRLeCH0KzMOkIFF2dpkoW0/9XD22aUwmMJFHkKPb7ncGRpASYATafsV9N+qNq6CTYjQ2e01A0tAu8l4hDTksH/GqnpeAAICCJP72H+yGckAPhmmrnIv9BD7hgkAUBZ0+qcK1YZhpiArfO099X6bRoi+1ISAmlwS+3atWKNOL9SZWqU++qOFcqqohukYqpypG5KJofKzzESEJL3uXmwKp0s2BLVp7XZ1UE7QCoRQhLFzoWw4xO+LJLhCiIfV2ZMHiev0mDd1Xo5+vrRTRZGqOQgKHDju/KeUoU8AB8skyVW8/VU8xrFvd3rdHsAlutwKxnCsgA4ZEwQnZuLo5t+uzeEvIPA7//eXP3xx8t3764uR1cX19cX/+zuD4YZnDHJyEb4XlxoxRoRLKgh4CyXL9f+7/fn59fX51fvLi8uR/8Pt5d6BuHvpgWLae3CX5wK5To9WXDFeMXD1dfgi6CHYCdUKc8+v0PLPEsswrM8y1rfzAKdYSgSHlCU/uH9PFcFoCLiicyVv/j0bf44//bk5OTs7O3xcfV/W7I0iax1ApxVUUn/9uHx25ev3rx58/rozdGbN9RvPppaXlpaRoVfXFxFiZ7+aCqXW15YzC0t4/3F1elPFlaWl5dzuZXVlZXlpZWpj1HLV/HOfby1lFu999N5HDtPavtybnlx5dOf4ESTYk9eFhZ//rNF8pjQhdzi4vIvf7qwtICPlsEgcmAUd+46PVT2VhKnQJW0z204o2az3e60W51Ot3Ehz2TX3cHkMRqPuu+luaxDLJ2kSbPRSs6pjajTSFpZE5CUZOE5Ndvsx1DqLbL+30quX+VA3EGcgLAW+GvrqyfjEZH6RLEPBu3vq1NBM3AJ/UCNc4yBvh32IGcDsHkIqmjsLg5GcbuRNkE2Wll0q+b6TQfR5PtIwii6YA+arcnugROQBfoxvTzI3DB2fRyQxPbl6WoDOkmYUEIw+va3//NVO2s2s0aaZs1GeivOGrGITCfrHeD7sbDlpCbQCA8X9ahpzjY6duRZHhgO0nCoLCW+LkF74kPw81Z1N7YhVHQEg6VrcrO81NYlw1ZFuFvTpM7xfZerQ+6yNVSFWtn++tdjFGwvJhnt+WavPm0nGvQ9iUnDFBvaltcwXFe3HRjMtfr6UrsH8wRhCgyNvLG83IQUNjXLRnTbapveSUMZ2G+ifhuO1qgs9zBuEHbbMTTbGJysujzwoEpzAs/VKf+bX12AafmTlAxi8KU5N5YtlH/wF4w/Ubb9pmk5HsiIixFlxnKWeYTdAnOQ8mNxqeWaLgDHJE+9Q+8njgLoIwxKNfV2Nddxoc0NU3OBi3L/5KEnVOh6ndSjWp3yvv7VOfiQT+hMFLnWBTfjhjLB/wn9UVNp15+st7i2AbiTm+ZCo+0lie9MNm38C3mp6amqDVuZwCS1U9uNPB3GQzJDoOotarHlTdauQGINTe4fr/pcvc6DDhBKUsb1B8AuK5rEkG1fslNOAN6ig+tqlqFk0rbXcIi8g5Uxhra+1OxNNhOixE0S91wm6z9AF3jACRy5Xd9NPAkT1y0Fr1qrnGv7qmEp8J2BejI8XQlINQYXBBtgKt63v75IIJVCIpnAC8+ZaQf+UxEr5KFGwo7XsBAABjghHNzWlhqtIAHeE30VB2NxuRHoLgysQpEbYpPeJeshuoJToAhJzWqu6epwpy0ZhmppvePVWCRslEU9qFXLwbdPx6kfkB0qx8VJL9kZJ1FMHdRDR/0WI2nbacATDgSmY9pGU11stdxJtIS+HgVjabUZKgg8+B5W1xB/YQA/wIT4nyFn1aWGQ8xhKiBUljY4vh+qKIc0XUP41UvxN5+N08B1UJAnC+Ln7IydKIapmAbooyHE8o7bgmVdFxFshVYM+zehziM3SOAxZyStNGPDVeAuC+e3+/Re7OrKZPwajNAuL7Q9xYQ4h40sDfa/H6ks6CB8QDhx8PVfjmObEMoA6efbfW7eSmB8ZDMGoaqRshmmho9ipxk+DNwx59ptB+kCwPGSwBtJucw3Aw1Txuw0s1vZTX0Bgyf8Aay5XVpo+2CSkuEgHwyVxB9TqdV5gUcS1Ongy8+uMxROjwCUH1lj9m6QKibxPdS8ISfSrtuB7y1c3LctrWPOt7pkO8EnishzzvlcC/63kSsWYkRq1fZj37FAPgy8aaktarlJ8oCcwjJNpQf7c1WhygigwzUOfORX45j4M4Tc93zvkplxAklUNBHG4xUp4XadGLFFZgQ8M5vqfJZauDbYN1FkQz6X+hC/oLo4QJXT6o7rqBLBTpVI7EZtoW1DeSMeRIS12H2z4nDlShmUgCakx/vq81HomGCzJEE8s8fMNy9RLNpZq93C76twp33bHQ47nU6v3x11f0iXzt/3x+fnkPij8/PBH+zc5WWr3+x2ms3OoN/8IB2Mh61Wq9dptTutZvaDuHIFmQep2O830nbjx/KjQWj6sHZARL42fvP5jxcXY1CJwfl4OOz9Ub5zxFQwNNBBPCvS4fKpjKHWJ3SgVpe+m6rqqB7gQiInirz1fKpEsARfKYPgVJTfreSR3GS7slYDr5Z/e4csfYNfkzUm8IG/mjo7OTo5PnpzfPzm9OQl/e/WeLLuwEPgSTzP6V/+ZHl7a2Nze2Nzc3t7Y31z5WebB4+ffrZ/cPDk8cHjg6drnzzc2drc2sbHW1vb27vLH+8+OXj8+ACfPX66e/D56s8ebW1u72xt46Ctzc2dhZ/hc3x4sH/wBGf4PPfn2+Rce48P9h7v49fin+M6k+O3d3e2tnYW7rDOn/wF+apJfn4juOmN+sPuYDQcDXvX9j3OJWspCkBa0eXw1WL/akAIAT7sn3e+Z9aMWCerQ4SEmlryZml4jso+JPIcp/nxdPX6vN8f9keEvw0GP57u2D4uphG+jpQPX0zLrgh7KKjQisAG9b3+TbPd6PY6bfg4u01ndBt6AGIETpD5ML/07rzdg7877TaO+MHYQaJBuyMeAQhys7T6ftQiqw3dXrfZbf1TdfPHQRtnwzd6YDT/SD+JVV2R8cR0ZaGR/5QD/6tCkkEvVctaYSfteG5K1iKRIk4vnOIFENkaTQC0XrWP5y+aUezHQUC23JwLZUeVWSI2aAacuR6erF7FAVm8IvvFof+uuH7bIJ0PbuSn+HdN7TsizbKIllodqGQeT/NajZkoAqbMVLTSTqNPpGockf1EbxhMixpL9oJrHIPjnLe54QBs3of+b6EkXUo7lgqdI/B1luckxj17eNUg344iQuiC2/LG+y7Gk5AlwjR2bsr7nsiILMuxOB766HRWkKo1ErEVjKdilrezAdm9i+MkRMEdRnOCVqORvTWCoLR/unDe9cLUg5YIs4Z9ruzaOiMzoMYizwk1/yx33o3jFHKDrBpFt4W1205A9o6jNAxj/7a874tVdjKZOi5oH0+xBv5kSLtBnS3r1Z3W0IsxWhggjtzzYFaUKkTKw148U3OOchc9sloP20L/exfyjq4yHFKqznOMyvhvV897UZQ0cDFQ1OCmuP6uHTWSiBgsbCbX1IHD1+psnShkhqdt2N9CdcLpaQ7jUEvbjVHcaCY4PG0k/jCZFlSAF9zFVhm2ZB3ncH6UY7BTkFT/CnrZgDKoCzWGZ0TGfXv/ogW9DQOkGfTZbWn9thU3MJIwJEH1obrnSxgpw9ZJF0vFOZnhNagH+JesyVTMynajT5hrBEIOF54T/0+2y2imWgF/PF0edwgfSz1coQH9vaPLABOWFlSeFare2/tXjSCDNMboG63wfWnjfRPn+lO8Rs51ZdeVcHFRqDPwQdU5mhEUmiNLBbAKW3bp7UYvSCf+i3H9kTunqNCzZEcDVqqax7lRy4X+DskiRORcgi/oJJYEEagmIj5WrzH/DIo3C6IkeF9cuwF/jGMf7kIVv0b8SbCzwDEsz7Cc8+Yur9IEUQk/o6sGtZ31kyauH6U4i9eP5kSZXJooeozSPMoN2z6iI8zIJnNwreyYMtnvEwRGRI11T5av2iH5GC5Agfue2rhtEv2LBIAGdr+ndn2lzjEcR8zPse4Rib9adSLYkQU2hfmj3KdkczFOgkE4w5P8mCwpwD/2cW7cBR+LE5fsekRXCok/galzZM2Jq3unK5cdMvGMrFD4wYfi+k0zzuJGRtRV5N1Se8h/HhYjy2MM45xM8QrAgKnBB6xQN6mt1tAP4gZyCCNILsJZWa4gWQh7rteqJsm/AHOL4SREyJW0Zch1FsgJe/JCLcmvXrRJ7wU+JDta3xfWbroTKEmzJIy89+X9UGTI+j6yuS7Q/tt7nHSGQlWGeK3WKbG4mbWJtLctUD7XGQSzjFQqV1DfytVShbZe5vqpCTgJJkv+3lja1mBKkkxcFSFqnOTGTX9CWMjTucxvvMscf9IcFdihc1nYd7gqQ+APmFmvmG9mrcyxHfBNW7ccpcnuDP9wcfXu4vLq4uLd9eUfWwt2YpuEDOPFs9uVlX94P7y4urq6vLi4vrr4Z+sgTSwb2sQNPSe2+/UHf/iefPzu3dX15fXFv9S2//ndFf64vLp+d30x+Bf+SS8ku3me53iBa3RKv/iy8OoY9fn1G9TpV+W/ny/psijLEuk/43jj9OeHb4+PSO3GQadHxd/c4TWyvo1ihJoo2S8WTqg8lP4pHm8LJ8xfzwpgPmQDTSSLaN7fzKkaHCOTPQdREZ3f5vKnJyfHJ29Pjt+enBzR/+dP5om4X4Hoz60uLS9N/3T+4eqD5dXlldX7qyurD+Y+mc0tT9YCoPlXlpenP7ozMzdLnrPTc4tT0PcziwuLc7OL0PcL83O5T386v0R2B/Cl3NJibuXOJytLKysrqyvLOOv91Yef/vcLK6urufur+P/9ldXc1FRwCerU+VNFbV7L2+mP48urqzEsfHV9/g/BbHLZ6nX7PVJRO+1bZkF3ZZMsdqPcGnrzaMNpIBZIvSIafnC6MByQQ/EFlOfWh+P125uLy/PxBV7w/GPx6bvL8/7FCJRufH7R+5GZiTuOO2FnXuDbI2O3e5W1wOYaWbPTbt4mC82BF3hhQvaIPXcsLBkKIwDqCHqwnHu6Fdka2CvEODzCZ6XlUdNHeYDGIYsC12/XvicDAVlogDSmP1T+8rqXNDOyXIRzJtcC9KcI9eroOl7VhrSTDkizEhIMNTwY+XNBomhE3WDSlpTWF2QEehmUtlwFBTRebuo6zyObamBzPO2dLbc98HbwIRmSVOwebdzEpLPADklDSHCV//UAXMBywwDRHFh9dsaLFJNIfYNssbbV3daAaP0UHCNJ/XG4mCQ6WfomW36O1hFyKlehSbLipUy7bzY8DdIeDIrlFZkJ3uZ6keVAwdum7Xv66GTtBtUP2QEAgoS6Lv7qouFHZLfPAUdwL4Qpsv4Jvavrugv9oO41B1ngAv2hj7PoPFxIYg2ngwSwYYIOM6+Q7kCWbGBAzymvN12tJgFSFB78mA1Ol3sh5OGkRcRzjPHR+vsWqi+p/6kfgX98fp4S4UnEDOr7BX/Py3TL1G3S4WAqTXWnOQrJZhpMEGXx2JsPY8skK0iWhYO6/JJaJ4u3FRA2plZS32yZmiQCzFle4kUhepvrBoYHPDEJpujnx2T/IZv0p8Vx5r2nPrtskKWPCOGWJE6fnfVSVTeImCX7uYm0l41Q+Ei7n4+qOQyW4tBx7dAybIxB7XKLGlshzXFA43qlZLzZsjUFQCHyssKJPObfDxXP1TF/KFh9dETqX0rOBU7WCG9Ln43jSb+BB0YY+hfcrJ/8SX1C0jl2Ih1kQ1w/QrnCj3/pLySZrjkezmdjmD12TmQqpMGgXqPYWtF6vemoqLwovwqpf35+CfO3yFa5TgZ8frRx2YCj0ywAoYvd69KvRvAsweYJSl9AfzYM2zVtoh5NqyntNnrgX6SjBBngXfjzUQodCAcFxP4ddk6CniNru0iCcsl4vWmDfwLpGIl0UPn51X5kE/FpkV0zdfhm/WZSj1CSo7jl31C/PifdmpDzYRK6/jk3HSQ6Wf6CtSDbMwnx54PZIIOhuWH/+TAyyeRdjNE32+yiLlAoxFDTDFWm9DfbtsqKEi8JGAInBCf3+4FNqgnpTnKN4THsjzqahqRBhax//+V5gthyPcLvPe+cv+vGimGQlifV9IyGstsYT3xFKEwYjcLZKCWbfy5pP3G1Tn1OYUnvCE3oAF2yEH8KI0Gc8DIJQxJ/iP/JApaN34PTrffIu8mMGiBB70tk/oE3mR340Iid8lLEq4GcNSzPaivb2ZiE66SdIQzOo/k4M3TNIu0vmNGAnZPZKrCnVgMGVcsm/G+g9HMcz9Ulnk2LS70YyWd5tkH2rJH/7xvIJ9KQCUKV3JZ+Nc5CspqAkAyRf+yMHUD3aZaqkjXATNpNOh4AF773kHkDdy4MkR/GxD6W1mbmBYYqUKT3NF+hCurLTUsCn6rWgIF4uKe5tqvZJJihxlS1/+bRVSNyLBRnsurlnRc/H8YEG8g/zzXG9ZnebXswmOjD/qj3Q7R/+cerm9t3Nx9u3t1+f/3PncXBh+GQiMcRfrr/6CxGkT1ZHSJNGU6ntNNppnGTsKsmAvaCWX1/Pbog3xgR0flfy9v/8g/kdO/evftwe3X1//L/0x8+gA9cgSNcXF6f/zfzL54VTlCIodHPUJiLv51/g7gqlckWUblUqB/+4jB/dHxy8vYtqfBH1N/8/HfPvvj666+++N1XX3375e8O/938s9fPnr948fzwuxeH3z07/k+/OM6fEC5wenoMxkD/+/lKtVCkyGZHuVgpSv9prVQqUHmqlCfmK9X++qPF1Qcr91GL7z9Yvf/g4eyfL91fXl1dvf9wdfn+gwcPFj9ZfvTgIR6PHjx49PDh2vwnufv3Vx+sPnyI15UHa3Of4HgQg9zKKkhCbvnux8vr9x+srT9aX8eX7m/OfLz6AN/Hdx/cxzke3v3ZfZwc17t//yFeH07f04cBkjMh7Vep35ceKU3XdX2HtPxFTpudjYeNNtnrJwssrRtmsdkDkGYZ2ZSP04vquhFM8h3lCxjSPF4an/dHkP79Qa/fbf+QX5107mUAAEJBL17uNVuo5kGQED0S9PPTuimQBlhQJFXkQn5dNKuCzLMMahr4OT0fBArqj6UTQDd61VwQqIqhKaKmqobQKm7LMvQ0kdSgybT1OtdLPLJdaXuAbevy6FHDlWTdkARVMwSue3gQT3b2SMO/KHBJcUoy6hzUGDCUq9Mmvc7KZbIbBHpeYyilPOfh+4Kikv0tScnKOU+TQOhEVoToYN3SOs8VSTs8vFmkzuRXC21fM1VkrEV25fon9zO5hvI0aSjgmfjZbiCxkiDUIWdqRE9/qhhV1E6BNKGifrIbHPRmha2wdKVerdj0rBMKZD9cVEmXcoNe8DVOVkiHg4izxMUNHsUASAAKX6oUjFfL3clGi0rqlamOju83SKctKyuojiIdfHfgqxDSUMsCyyq0nb+rWlDjHFmehgUcdo3VGIasf9XIDrVGz9ueMNka1DVDFdJqztNFlXRYEL3HpYUNsU6VaNLNQPbzjMOlNunWIuvzKBv64Oh+rHLkcIxf5OvJ4b5L+m3rEocB8PXwbEa2gBvCZDzwN/OI12v1KhQPSxYltMqMZ0swpyqoliHLaWUpMOAr0p1H1oOiwpbEUtVqiSqAEhXfGq9XWpP9AMM28KoPjh/FmiBxEiOqnKLVwhePPQniC/VarNfFunMyLZhwjgguySHs7NqaoKG2c2XIebZeNelZz1clXZERQ6oqpZWcbwqYjcAJIiq+W9oQa5VaqUI6rjAA/dVKh+wvgq2A1GlK/+hhhsJAvM8TxZm8OAhEKF9OYonDa+7pjGCwkwEgPETBYdY4baKGMYgqQ8nUrBtosqmRFTMokrS86FsT/QH3yzLrUmsSR1rpqHKRKtUo/eVK2wOVU0n3Dijt4OhBJnKkk5ITNbbOZC/2iP5jJgKQY2r+6YxsMCJxBtnhZCxmg1NqNIXZ0zX4X6/Oub5CNpdRHWRdTCqLvikSaWPICGM2oNYYgaJoChK9Su4HOFxpAf8VFexD0y2t++ZBgvo8adbGsx6/2AsEjqtxZDO1xtFefloyyfWhn0WFqTrIP5VGALBslSy66PSs7SPwNYU07etSjPxTZUS0qCikqTcrbgj1UiFfJZSkWi2qr5fbtuGaukFywFZ6mL8O14pkjVGQK+nhgQumwGIGLIl6/2RGNDhGJDEp8HXGZtfqOlmYqtfZeoUpK/S8hwvCAKpCGj6z8qrvCCRaZTAOnk/ONnkG5bhYIoy8XNIPUf90E5WX9Kdq+vDoYSoKZKUXRiP2OtzzlSonMuQNrl4Nj+/KTh3shQU44OnX11i9xtXqbK1MGlTM6pzhqYpOVtfhViWrz0/ib5KAmswHyD+2jGNLNQ5pcGa8zHUcmaCxqtikX+n0QaSwGqKVlyR4OH65g/9DLLAEkyQ+PJlS1CoHSc7Vany9apXXajJVhO3pCmlYlMvzllFjJXhwMmHY35XxXdiqTkDQL6xxHOCvfJYvFEvFgvJqrmGIGgiFrpD91O7rhxH4QY2XazTCn4m/PXABLFSVrPbwfNV8OxuMyL0N8eQOnmBor7tty/Nif3K/gtnV5roXrU476/Za0HDNG3m+30/aTbIFnTUa8Q2zGUaa6WqmDc7rax1q5cNlvwP9Oer0Br32HysPL0i/RJxkLbKq9P3ZwagRBaBgk/szgovyX/zt4bffPvv2m2ffvnj+/Ls3fzX7N6++/OrrZ19/8/W3337x9eFv/sevT16/efXy+M3Lo6PXrwq/ufP8+OXLw8NXrw7JI/9/zP7t13/3299++cWXX37xxd//3Yv/9dOjs5PTI7JcAJX/uvwf7j3/7rvvnn/z7fMXz5+9eHb0b5eeP3/2/Jvnz/CfZ8++efUfPtp++uTzp0+ePv3s6RO8rv9s/fHe3v7+7v7B/t7ewcHDn27s7e3u7u/u7eD3/pPlTzZ3tnd3yM0C2/s7O7urP9v9/Olj8mW8PHn62YNP9p8ePHm8/+TJZ0/IX6v/3We/+vWvPvvLX3+O37/+7H+5/6/2caknj5/g+CdPH3++Ou2OUN+b5Aa5TqtxpW0JDef/3y9xrSZ7T00sokxcyCNNywozpi2RThtkBInHl9vtUbvT7eLLzW6reUPPN1uES0C9kNuirr579OH68uLqEv8ubi7O/1j4rNNtZq0WKEGr0WpelafDhgmsJOs7rq03rHXZRW1mEZuI8rpfn5M0wvUJXNaBD2eLhjBptYAAqdOUc7TdSkzDQwC4nmXJo/pi5ioa4EclqCV2Xj287WbNJhR/q9loRN+XD3qeRvanyYKToQwqs2ZAGgM0QwerkBNpiwH+cjWWLFDXGKM2w3ElIrURsRXg0fGcXC8XCpUqVSzUinn5xXbqyDZBR+hQQ8nopdASSfMSWUBS2OjFoxuyFk3uTor9JLgtfNYgzajkdiddk+SUmrYDcGtDIDflmXIsb4pWnSPrszWAUNWrz8gc8rtOkUXQCmUdzSpMPn8KuKmUqPJb6fVu4hoemBeKru4ovdp8YkkgUxK5vUHmmy82rpoeBGWchmRZ9Jp62nLIbj3KiW1qQrs04wYcuL9CtuzJ/WdrvIW6DIgG/tUoqz7Fy2SniwIoV2oV9WheqIH7g8ySFta8crgVeapjId0xBtNsVJcinYCNAjwVxXr23cPbhkcWIAPSMulflZ42LGXSLwl5oEuNItl/VMnfKtkCjsUN0UBpIiuqLOqgXZvmZRCROsxPk361tzMSc0aV6qUiWYMpat/tpAFBO2vSP6Fm1SVPFRWW3M8nqxKbvdq6hfTxJs3lQexeFZ60XPAJXTAUxVD4rDzrJuROBhXRYlhaIG/xOlnMhPNRDhmDnuUkWJ60y0HxlZSjeZkuFYuVszxVrpYL2svdNDQxctI9oThiUl8INJbsVpEePo7Nnj+6Trw4JLdokH7FD8WnTUfSTEU1NU1W5FZp1otArUyy+40oSpUNHvUP8CwILCZs0XOcWKmD2SLeq2xFO56VmGrhjCLbi8V8Xn65nZDdaNKNgajW2+VcrApAaglsAhQxeb55HbtkKZss6GfuNa5vkalO7jdV1VZhyoklQyP9ZwqiINM2WaVKM2yNIXyFNplZXkIdIPu3cEPVOp2TauAZkMBEARaUF5upR9rDHNLDZph9Gv6XSakgHWyamD5fu80AJyG5PTJOgmvqSZt0SiqSZdjAj2bpnh2KMB+4qoogisQN3iS7Iwh+0MGaXb/LybUaKUWkZJTdk1mFLdCQn+UCVSvnzZebqUOYgaFP7iFt1hZ9cm8Z4bwKQiD9bv0mIzdPBmRRKXGuC5+1XOSfbiomZITYoKbsyLJhfbJbr+qJuIH6ywgs6Vjh+Dr4nyRSdbL8jRCgit7pHOK/SG7lyVNUqagcbic24sbUwPhxgnZlIdHB4zSVZ4kLsu82r9IwSQMnICUO8fc48zRy6wCcYyhyuzBrxxq5tQjeNzQ1ljY5E9yXJdsdoOR2jezPkXZVsglXo/XjBcI3KkjJIghnQXyx3fDI5itR7xhFu7zYMAn0iIrMyTLXPNx41yD3T5LdqjR0b6nPM+A3IAApq8t6uzJtkX5bSdRkckNgLK5zCmKdrZeR71TFKE8D/yAt6Cq5qaggH8/A/6X8WaFcyJdL5P7n2JMU0r8iI6mEdnkhIPsrZD+ixnNM9u36VWj4XuDZxPzWqPhZYvGk9R4MFhw2pWazcbuNWt7Osma7ce1uGi3Hndxw5kPBZeK8lSik2wSghTRtUXOeRRotiLHg9mbpYDhG7Wq2O41OK0vfiwuDlh9EZPsUfMJ792bz97coPuPx+PLy6mrw36pPL1tpO213G81G2squ2Z8f8oUySSfYkyrzz2af5d+gdp+cHB8dn74u/fYX3568PH59+Or1y1evXr8++80vvjn59sWLF4cvyOPw5D8ulhi6WKVIz2CZKjH/1x2o+3whXyiAEeXPuP99loCBQAigQPZ3/vNKpQT8QPyQw8/E3/x/UWZMXQ=='


class Sim:

    def __init__(self, n: int, dx: float, depth: float):
        self.w = w = n + 1
        self.n, self.dx, self.rest = n, dx, depth
        self.d = [depth] * (w * w)
        edges = [(y * w + x, y * w + x + 1)
                 for y in range(w) for x in range(w - 1)]
        edges += [(y * w + x, (y + 1) * w + x)
                  for y in range(w - 1) for x in range(w)]
        self.edges = edges
        self.f = [0.0] * len(edges)

    def step(self, dt: float) -> None:
        d, f, edges = self.d, self.f, self.edges
        area = self.dx * self.dx
        damp = 1.0 - 0.25 * dt
        gdt = G * dt
        out = [0.0] * len(d)
        for e, (a, b) in enumerate(edges):
            da, db = d[a], d[b]
            q = f[e] * damp + gdt * (da + db) * 0.5 * (da - db)
            f[e] = q
            if q > 0.0:
                out[a] += q
            else:
                out[b] -= q
        scale = [1.0 if o * dt <= v * area else v * area / (o * dt)
                 for o, v in zip(out, d)]
        k = dt / area
        for e, (a, b) in enumerate(edges):
            q = f[e]
            q *= scale[a] if q > 0.0 else scale[b]
            f[e] = q
            d[a] -= q * k
            d[b] += q * k

    def point(self, gx: float, gz: float) -> int:
        w = self.w
        x = min(w - 1, max(0, int(gx + 0.5)))
        z = min(w - 1, max(0, int(gz + 0.5)))
        return z * w + x

    def move(self, a: int, b: int, amount: float) -> None:
        amount = min(amount, self.d[a])
        self.d[a] -= amount
        self.d[b] += amount

    def crater(self, gx: float, gz: float, amount: float,
               radius: float = 2.0) -> None:
        w = self.w
        reach = int(radius * 2) + 1
        cx, cz = int(gx + 0.5), int(gz + 0.5)
        cells = []
        for z in range(max(0, cz - reach), min(w, cz + reach + 1)):
            for x in range(max(0, cx - reach), min(w, cx + reach + 1)):
                r2 = ((x - gx) ** 2 + (z - gz) ** 2) / (radius * radius)
                cells.append((z * w + x, (1.0 - r2) * math.exp(-r2)))
        if not cells:
            return
        mean = sum(v for _i, v in cells) / len(cells)
        d = self.d
        for i, v in cells:
            if v > mean:
                amount = min(amount, d[i] / (v - mean))
        for i, v in cells:
            d[i] -= amount * (v - mean)

    def height(self, gx: float, gz: float) -> float:
        w, d = self.w, self.d
        x = min(w - 2, max(0, int(gx)))
        z = min(w - 2, max(0, int(gz)))
        u, v = min(1.0, max(0.0, gx - x)), min(1.0, max(0.0, gz - z))
        i = z * w + x
        return ((d[i] * (1 - u) + d[i + 1] * u) * (1 - v)
                + (d[i + w] * (1 - u) + d[i + w + 1] * u) * v)

    def tiles(self) -> list[tuple[int, int, int] | None]:
        w, n, rest = self.w, self.n, self.rest
        h = [max(0.0, rest + (v - rest) * GAIN) if v > 0.01 else 0.0
             for v in self.d]
        q = [int(v / STEP + 0.5) for v in h]
        res: list[tuple[int, int, int] | None] = []
        for z in range(n):
            for x in range(n):
                i = z * w + x
                c = (q[i], q[i + 1], q[i + w], q[i + w + 1])
                base = min(c)
                if max(c) == 0:
                    res.append(None)
                    continue
                code = 0
                for j in (3, 2, 1, 0):
                    code = code * K + min(K - 1, c[j] - base)
                a, b, e, f = h[i], h[i + 1], h[i + w], h[i + w + 1]
                lift = (a + b + e + f) / 4 - rest
                slope = (b - a + f - e + e - a + f - b) / (2 * self.dx)
                light = SHADE * (1.6 * lift + 0.5 * slope)
                shade = int(min(0.6, max(-0.45, light)) * 16 + 100.5) - 100
                res.append((base, code, shade))
        return res


def _path(rel: str) -> str:
    return os.path.join(babase.app.env.python_directory_user, rel)


def _write(rel: str, data: bytes) -> None:
    path = _path(rel)
    if os.path.isfile(path) and os.path.getsize(path) == len(data):
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'wb') as f:
        f.write(data)


def mesh_name(code: int) -> str:
    return f'water2_{N}_{int(STEP * 1000)}_{code}'


def patch_bob(corners: list[float]) -> bytes:
    h00, h10, h01, h11 = corners
    verts, idx = bytearray(), []
    for j in range(3):
        v = j / 2
        for i in range(3):
            u = i / 2
            y = ((h00 * (1 - u) + h10 * u) * (1 - v)
                 + (h01 * (1 - u) + h11 * u) * v)
            sx = ((h10 - h00) * (1 - v) + (h11 - h01) * v) / TILE
            sz = ((h01 - h00) * (1 - u) + (h11 - h10) * u) / TILE
            ln = math.sqrt(sx * sx + 1 + sz * sz)
            verts += struct.pack(
                '<3f2H3h2x', (u - 0.5) * TILE, y, (v - 0.5) * TILE,
                int(u * 65535), int(v * 65535),
                int(-sx / ln * 32767), int(32767 / ln), int(-sz / ln * 32767))
    for j in range(2):
        for i in range(2):
            a = j * 3 + i
            idx += [a, a + 3, a + 4, a, a + 4, a + 1]
    return (struct.pack('<4I', 45623, 1, 9, len(idx) // 3) + bytes(verts)
            + struct.pack(f'<{len(idx)}H', *idx))


def water_texture() -> tuple[bytes, bytes]:
    ktx = bytearray(b'\xabKTX 11\xbb\r\n\x1a\n')
    ktx += struct.pack('<13I', 0x04030201, 0, 1, 0, 0x8D64, 0x1907,
                       64, 64, 0, 0, 1, 7, 0)
    dds = bytearray(b'DDS ')
    dds += struct.pack('<7I44x', 124, 0x1 | 0x2 | 0x4 | 0x1000 | 0x20000,
                       64, 64, 2048, 0, 7)
    dds += struct.pack('<2I4s5I', 32, 4, b'DXT1', 0, 0, 0, 0, 0)
    dds += struct.pack('<5I', 0x401008, 0, 0, 0, 0)
    for size in (64, 32, 16, 8, 4, 2, 1):
        blocks = max(1, size // 4)
        etc, dxt = bytearray(), bytearray()
        for y in range(blocks):
            for x in range(blocks):
                a, b = x / blocks * math.tau, y / blocks * math.tau
                s = 0.0 if blocks < 4 else (
                    math.sin(a + 2 * b) + math.sin(2 * a - b)) / 2
                r, g, bl = (int(c + s * 22) for c in (150, 205, 232))
                etc += bytes((r & 0xF8, g & 0xF8, bl & 0xF8, 2, 0, 0, 0, 0))
                c565 = (r >> 3) << 11 | (g >> 2) << 5 | bl >> 3
                dxt += struct.pack('<2HI', c565, c565, 0)
        ktx += struct.pack('<I', len(etc)) + etc
        dds += dxt
    return bytes(ktx), bytes(dds)


def bake() -> None:
    for code in range(K ** 4):
        levels = [code // K ** j % K for j in range(4)]
        if min(levels) == 0:
            _write(f'meshes/{mesh_name(code)}.bob',
                   patch_bob([v * STEP for v in levels]))
    ktx, dds = water_texture()
    _write('textures/water_surface.ktx', ktx)
    _write('textures/water_surface.dds', dds)
    _write('audio/water_splash.ogg', base64.b64decode(SPLASH_OGG))


def _has_clients() -> bool:
    return any(c['client_id'] != -1 for c in bs.get_game_roster())


class Water:

    def __init__(self, activity: bs.Activity, depth: float):
        game_map = activity.map
        if isinstance(game_map, WaterMap):
            self.floor, cx, cz = 0.0, 0.0, 0.0
        else:
            spawns = game_map.ffa_spawn_points
            self.floor = sorted(p[1] for p in spawns)[len(spawns) // 2] - 0.1
            cx = sum(p[0] for p in spawns) / len(spawns)
            cz = sum(p[2] for p in spawns) / len(spawns)
        self.x0, self.z0 = cx - N * TILE / 2, cz - N * TILE / 2
        self.sim = Sim(N, TILE, depth)
        self.meshes: dict[int, bs.Mesh] = {}
        self.seen: dict[bs.Node, bool] = {}
        self.blasts: set[bs.Node] = set()
        self.cooldown = 0.0
        self.n, self.tile, self.hz = N, TILE, HZ
        self.cost = 0.0
        texture = bs.gettexture('water_surface')
        self.sound = bs.getsound('water_splash')
        self.state: list[tuple[int, int, int] | None] = [None] * (N * N)
        self.nodes = [bs.newnode('terrain', attrs={
            'color_texture': texture, 'mesh': self._mesh(0),
            'position': (0, -100, 0), 'opacity': 0.55, 'lighting': True,
            'color': COLOR, 'reflection': 'soft',
            'reflection_scale': (0.3, 0.4, 0.55),
            'affect_bg_dynamics': False,
        }) for _ in range(N * N)]
        self.timer = bs.Timer(1.0 / HZ, self.tick, repeat=True)

    def _mesh(self, code: int) -> bs.Mesh:
        mesh = self.meshes.get(code)
        if mesh is None:
            mesh = self.meshes[code] = bs.getmesh(mesh_name(code))
        return mesh

    def stop(self) -> None:
        self.timer = None
        for node in self.nodes:
            if node:
                node.delete()
        for node in self.seen:
            if node and node.getnodetype() in ('prop', 'bomb'):
                node.gravity_scale = 1.0
        self.seen = {}

    def _splash(self, x: float, y: float, z: float, power: float) -> None:
        if self.cooldown > 0.0:
            return
        self.cooldown = 0.1
        self.sound.play(volume=min(1.0, power * 0.25), position=(x, y, z))
        bs.emitfx(position=(x, y, z), velocity=(0, 2 + power, 0),
                  count=int(6 + 5 * power), scale=0.8, spread=0.5,
                  chunk_type='sweat')

    def tick(self) -> None:
        if _has_clients():
            self.stop()
            babase.screenmessage('Water off: other players joined.')
            return
        started = time.perf_counter()
        dt = 1.0 / HZ
        sim = self.sim
        self.cooldown -= dt
        self._bodies(dt)
        if random.random() < 0.15:
            i = random.randrange(sim.w * sim.w - 1)
            sim.move(i, i + 1, 0.025)
        speed = math.sqrt(G * max(sim.rest * 2, 0.1))
        steps = max(2, math.ceil(speed * dt / (0.45 * sim.dx)))
        for _ in range(steps):
            sim.step(dt / steps)
        for i, tile in enumerate(sim.tiles()):
            old = self.state[i]
            if tile == old:
                continue
            node = self.nodes[i]
            x = self.x0 + (i % N + 0.5) * TILE
            z = self.z0 + (i // N + 0.5) * TILE
            if tile is None:
                node.position = (x, -100, z)
            else:
                if old is None or old[1] != tile[1]:
                    node.mesh = self._mesh(tile[1])
                if old is None or old[0] != tile[0]:
                    node.position = (x, self.floor + tile[0] * STEP, z)
                if old is None or old[2] != tile[2]:
                    k = 1.0 + tile[2] / 16
                    foam = max(0, tile[2] - 3) * 0.08
                    node.color = (COLOR[0] * k + foam, COLOR[1] * k + foam,
                                  COLOR[2] * k + foam)
            self.state[i] = tile
        spent = time.perf_counter() - started
        self.cost += (spent - self.cost) * (0.1 if self.cost else 1.0)

    def _bodies(self, dt: float) -> None:
        sim = self.sim
        seen: dict[bs.Node, bool] = {}
        blasts: set[bs.Node] = set()
        for node in bs.getnodes():
            kind = node.getnodetype()
            if kind not in ('spaz', 'prop', 'bomb', 'explosion'):
                continue
            x, y, z = node.position
            gx, gz = (x - self.x0) / self.tile, (z - self.z0) / self.tile
            if not (0 <= gx <= self.n and 0 <= gz <= self.n):
                if kind in ('prop', 'bomb') and self.seen.get(node):
                    node.gravity_scale = 1.0
                continue
            surface = self.floor + sim.height(gx, gz)
            if kind == 'explosion':
                blasts.add(node)
                if node not in self.blasts and y - surface < 1.5:
                    sim.crater(gx, gz, 0.4, 2.0 * self.n / 16)
                    self._splash(x, surface, z, 3.0)
                continue
            vx, vy, vz = node.velocity
            sub = min(1.0, max(0.0, (surface - y) / 0.5 + 0.3))
            wet = sub > 0.0
            seen[node] = wet
            if wet:
                speed = math.hypot(vx, vz)
                if speed > 0.3:
                    scale = self.n / 16
                    amount = min(4.0, speed) * 0.3 * dt
                    reach = max(0, int(scale) - 1)
                    for ox in range(-reach, reach + 1):
                        for oz in range(-reach, reach + 1):
                            here = sim.point(gx + ox, gz + oz)
                            ahead = sim.point(
                                gx + ox + 1.5 * scale * vx / speed,
                                gz + oz + 1.5 * scale * vz / speed)
                            if ahead != here:
                                sim.move(here, ahead, amount)
                if self.seen.get(node) is False and vy < -1.5:
                    power = min(3.0, -vy / 3)
                    sim.crater(gx, gz, 0.09 * power, 1.3 * self.n / 16)
                    self._splash(x, surface, z, power)
            if kind == 'spaz':
                if wet:
                    fx, fy, fz = -6 * vx, 18 * sub - 4 * vy, -6 * vz
                    mag = math.sqrt(fx * fx + fy * fy + fz * fz)
                    if mag > 0.1:
                        node.handlemessage('impulse', x, y, z, 0, 0, 0,
                                           mag * sub, 0, 0, 0, fx, fy, fz)
            elif wet:
                node.gravity_scale = 1.0 - 1.7 * sub
                k = max(0.0, 1.0 - 3.0 * sub * dt)
                node.velocity = (vx * k, vy * k, vz * k)
            elif self.seen.get(node):
                node.gravity_scale = 1.0
        self.seen, self.blasts = seen, blasts


BLOCKS_SIDE = 16
BLOCK = SIZE / BLOCKS_SIDE
SUB = 8
FPS = 60
DIP = 0.4
STEP_WAVE, SMALL_WAVE, MEDIUM_WAVE, BIG_WAVE = range(4)
KINDS = (
    (2, 48, 0.17, 0.35, 9.0, 1.1, 2.0),
    (3, 66, 0.28, 0.45, 7.5, 1.4, 1.4),
    (4, 90, 0.42, 0.60, 6.0, 1.6, 1.0),
    (6, 120, 0.60, 0.75, 5.0, 1.8, 0.7),
)
OPACITY = 0.65
LAYERS = 3
MAX_LIVE = 14


def _envelope(r: float, t: float, kind: int):
    span, frames, amp, width, _k, speed, decay = KINDS[kind]
    reach, life = span * BLOCK, frames / FPS
    if r >= reach or t >= life:
        return None
    rise = min(1.0, t / 0.12)
    scale = (amp * (1.0 - (r / reach) ** 4) ** 2 * rise * rise
             * (3 - 2 * rise) * (1.0 - (t / life) ** 2))
    front = 0.2 + speed * t
    ring = math.exp(-((r - front) / width) ** 2 - decay * t)
    core = math.exp(-(r / (width * 0.7)) ** 2 - 3 * t)
    return scale, front, ring, core


def ripple_height(r: float, t: float, kind: int = BIG_WAVE) -> float:
    env = _envelope(r, t, kind)
    if env is None:
        return 0.0
    scale, front, ring, core = env
    y = scale * (ring * 1.2 * math.cos((r - front) * KINDS[kind][4])
                 - core * math.cos(11 * t))
    return y if y >= 0.0 else DIP * math.tanh(y / DIP)


def ripple_weight(r: float, t: float, kind: int) -> float:
    env = _envelope(r, t, kind)
    return 0.0 if env is None else env[0] * (env[2] + env[3])


def _depth_color(u: float, v: float) -> tuple[int, int, int]:
    stops = ((0.0, (2, 8, 32)), (0.22, (6, 34, 92)), (0.42, (20, 100, 170)),
             (0.6, (50, 180, 220)), (0.8, (165, 232, 245)),
             (1.0, (255, 255, 255)))
    for (a, low), (b, high) in zip(stops, stops[1:]):
        if u <= b:
            k = max(0.0, (u - a) / (b - a))
            return tuple(int(x + (y - x) * k) for x, y in zip(low, high))
    return stops[-1][1]


def _tone(y: float, slope: float) -> int:
    u = 0.42 + y * (0.95 if y > 0 else 1.5) - 0.12 * slope
    return int(min(0.97, max(0.03, u)) * 65535)


def _block_bob(cx: float, cz: float, t: float, kind: int) -> bytes:
    step = BLOCK / SUB
    w = SUB + 1
    pad = w + 2
    hs = [ripple_height(math.hypot(cx - BLOCK / 2 + (i - 1) * step,
                                   cz - BLOCK / 2 + (j - 1) * step), t, kind)
          for j in range(pad) for i in range(pad)]
    verts, idx = bytearray(), []
    for j in range(w):
        for i in range(w):
            k = (j + 1) * pad + i + 1
            sx = (hs[k + 1] - hs[k - 1]) / (2 * step)
            sz = (hs[k + pad] - hs[k - pad]) / (2 * step)
            ln = math.sqrt(sx * sx + 1 + sz * sz)
            verts += struct.pack(
                '<3f2H3h2x', i * step - BLOCK / 2, hs[k],
                j * step - BLOCK / 2, _tone(hs[k], math.hypot(sx, sz)), 32768,
                int(-sx / ln * 32767), int(32767 / ln), int(-sz / ln * 32767))
    for j in range(SUB):
        for i in range(SUB):
            a = j * w + i
            idx += [a, a + w, a + w + 1, a, a + w + 1, a + 1]
    return (struct.pack('<4I', 45623, 1, w * w, len(idx) // 3) + bytes(verts)
            + struct.pack(f'<{len(idx)}H', *idx))


def _reached(kind: int, b: int) -> bool:
    span = KINDS[kind][0]
    return (b % span) ** 2 + (b // span) ** 2 < span * span


def bake_ripples() -> None:
    os.makedirs(_path('meshes'), exist_ok=True)
    _solid_textures('water_depth', _depth_color, 256, 16)
    if not os.path.isfile(_path('meshes/wrip4_flat.bob')):
        _write('meshes/wrip4_flat.bob', _block_bob(0, 0, 9.0, STEP_WAVE))
    for kind, (span, frames, *_rest) in enumerate(KINDS):
        for f in range(frames):
            for b in range(span * span):
                rel = f'meshes/wrip4_{kind}_{f}_{b}.bob'
                if _reached(kind, b) and not os.path.isfile(_path(rel)):
                    _write(rel, _block_bob((b % span + 0.5) * BLOCK,
                                           (b // span + 0.5) * BLOCK,
                                           f / FPS, kind))


def quadrant(ox: float, oz: float) -> tuple[int, int, int]:
    if ox > 0 and oz > 0:
        a, b, turns = ox, oz, 0
    elif ox > 0:
        a, b, turns = -oz, ox, 1
    elif oz < 0:
        a, b, turns = -ox, -oz, 2
    else:
        a, b, turns = oz, -ox, 3
    return int(a), int(b), turns


class RippleField:
    n, dx = BLOCKS_SIDE, BLOCK

    def __init__(self, depth: float):
        self.rest = depth
        self.live: list[dict] = []
        self.pending: list[tuple[int, int, int]] = []

    def drop(self, gx: float, gz: float, kind: int) -> None:
        self.pending.append((int(gx + 0.5), int(gz + 0.5), kind))

    def crater(self, gx: float, gz: float, amount: float = 0.0,
               radius: float = 0.0) -> None:
        self.drop(gx, gz, BIG_WAVE)

    def height(self, gx: float, gz: float) -> float:
        now = bs.time()
        total = sum(
            ripple_height(math.hypot(gx - r['x'], gz - r['z']) * BLOCK,
                          now - r['start'], r['kind'])
            for r in self.live if r['kind'] != STEP_WAVE)
        return self.rest + max(-DIP, min(0.7, total))


class RippleWater(Water):
    def __init__(self, activity: bs.Activity, depth: float):
        game_map = activity.map  # type: ignore[attr-defined]
        if isinstance(game_map, WaterMap):
            self.floor, cx, cz = 0.0, 0.0, 0.0
        else:
            spawns = game_map.ffa_spawn_points
            self.floor = sorted(p[1] for p in spawns)[len(spawns) // 2] - 0.1
            cx = sum(p[0] for p in spawns) / len(spawns)
            cz = sum(p[2] for p in spawns) / len(spawns)
        self.x0, self.z0 = cx - SIZE / 2, cz - SIZE / 2
        self.n, self.tile, self.hz = BLOCKS_SIDE, BLOCK, FPS
        self.sim = RippleField(depth)
        self.seen, self.blasts = {}, set()
        self.fall: dict[bs.Node, float] = {}
        self.travel: dict[bs.Node, tuple[float, float]] = {}
        self.cooldown, self.cost, self.frame = 0.0, 0.0, 0
        bake_ripples()
        self.flat = bs.getmesh('wrip4_flat')
        self.frames = [
            [[bs.getmesh(f'wrip4_{kind}_{f}_{b}') if _reached(kind, b)
              else self.flat for b in range(span * span)]
             for f in range(frames)]
            for kind, (span, frames, *_rest) in enumerate(KINDS)]
        self.weights = [
            [[ripple_weight(math.hypot(b % span + 0.5, b // span + 0.5)
                            * BLOCK, f / FPS, kind)
              for b in range(span * span)] for f in range(frames)]
            for kind, (span, frames, *_rest) in enumerate(KINDS)]
        self.sound = bs.getsound('water_splash')
        self.texture = bs.gettexture('water_depth')
        n = BLOCKS_SIDE
        self.spots = [(self.x0 + (i % n + 0.5) * BLOCK, self.floor + depth,
                       self.z0 + (i // n + 0.5) * BLOCK) for i in range(n * n)]
        self.layers = [[self._layer(k)] for k in range(n * n)]
        self.nodes = [layers[0][0] for layers in self.layers]
        self.dirty: set[int] = set()
        self.timer = bs.Timer(1.0 / FPS, self.tick, repeat=True)

    def _layer(self, k: int) -> list:
        node = bs.newnode('terrain', attrs={
            'color_texture': self.texture, 'mesh': self.flat,
            'position': self.spots[k], 'opacity': OPACITY, 'lighting': True,
            'color': (1.0, 1.0, 1.0), 'reflection': 'soft',
            'reflection_scale': (0.12, 0.16, 0.22),
            'affect_bg_dynamics': False,
        })
        return [node, (self.flat, 0, OPACITY)]

    def stop(self) -> None:
        for layers in self.layers:
            for node, _state in layers[1:]:
                if node:
                    node.delete()
            del layers[1:]
        super().stop()

    def _launch(self, x: int, z: int, kind: int) -> None:
        now = bs.time()
        live = self.sim.live
        if any(r['x'] == x and r['z'] == z and r['kind'] >= kind
               and now - r['start'] < 0.15 for r in live):
            return
        if len(live) >= MAX_LIVE:
            live.remove(min(live, key=lambda r: (r['kind'], r['start'])))
        live.append({'x': x, 'z': z, 'start': now, 'kind': kind})

    def _blend(self) -> None:
        n = BLOCKS_SIDE
        now = bs.time()
        found: dict[int, list] = {}
        for ripple in list(self.sim.live):
            kind, x, z = ripple['kind'], ripple['x'], ripple['z']
            span, frames = KINDS[kind][0], KINDS[kind][1]
            f = int((now - ripple['start']) * FPS)
            if f >= frames:
                self.sim.live.remove(ripple)
                continue
            meshes, weights = self.frames[kind][f], self.weights[kind][f]
            for j in range(max(0, z - span), min(n, z + span)):
                for i in range(max(0, x - span), min(n, x + span)):
                    a, b, turns = quadrant(i - x + 0.5, j - z + 0.5)
                    at = b * span + a
                    if meshes[at] is not self.flat:
                        found.setdefault(j * n + i, []).append(
                            (weights[at], meshes[at], turns))
        for k in self.dirty | set(found):
            self._show(k, found.get(k, []))
        self.dirty = set(found)

    def _show(self, k: int, parts: list) -> None:
        parts.sort(key=lambda p: p[0], reverse=True)
        parts = parts[:LAYERS]
        parts = parts[:1] + [p for p in parts[1:] if p[0] > 0.012]
        total = sum(p[0] for p in parts)
        if len(parts) < 2:
            wanted = [(parts[0][1], parts[0][2], OPACITY) if parts
                      else (self.flat, 0, OPACITY)]
        else:
            wanted = [
                (mesh, turns,
                 round(1.0 - (1.0 - OPACITY) ** (weight / total), 2))
                for weight, mesh, turns in parts]
        layers = self.layers[k]
        while len(layers) < len(wanted):
            layers.append(self._layer(k))
        while len(layers) > len(wanted):
            layers.pop()[0].delete()
        for layer, want in zip(layers, wanted):
            node, have = layer
            if have == want:
                continue
            if have[0] is not want[0]:
                node.mesh = want[0]
            if have[1] != want[1]:
                node.rotate = (0, 90 * want[1], 0)
            if have[2] != want[2]:
                node.opacity = want[2]
            layer[1] = want

    def _bodies(self, dt: float) -> None:
        sim = self.sim
        now = bs.time()
        level = self.floor + sim.rest
        seen: dict[bs.Node, bool] = {}
        fall: dict[bs.Node, float] = {}
        travel: dict[bs.Node, tuple[float, float]] = {}
        blasts: set[bs.Node] = set()
        for node in bs.getnodes():
            kind = node.getnodetype()
            if kind not in ('spaz', 'prop', 'bomb', 'explosion'):
                continue
            x, y, z = node.position
            gx, gz = (x - self.x0) / self.tile, (z - self.z0) / self.tile
            if not (0 <= gx <= self.n and 0 <= gz <= self.n):
                if kind in ('prop', 'bomb') and self.seen.get(node):
                    node.gravity_scale = 1.0
                continue
            surface = self.floor + sim.height(gx, gz)
            if kind == 'explosion':
                blasts.add(node)
                if node not in self.blasts and y - surface < 1.5:
                    sim.drop(gx, gz, BIG_WAVE)
                    self._splash(x, surface, z, 3.0)
                continue
            vx, vy, vz = node.velocity
            speed = math.hypot(vx, vz)
            sub = min(1.0, max(0.0, (surface - y) / 0.5 + 0.3))
            wet = y < level + 0.15
            seen[node] = wet
            fall[node] = -vy
            if wet:
                drop = max(-vy, self.fall.get(node, 0.0))
                gone, last = self.travel.get(node, (9.0, -9.0))
                gone += speed * dt
                if self.seen.get(node) is False and drop > 0.8:
                    impact = drop + 0.25 * speed
                    wave = (SMALL_WAVE if impact < 3.0 else
                            MEDIUM_WAVE if impact < 6.0 else BIG_WAVE)
                    sim.drop(gx, gz, wave)
                    self._splash(x, level, z, min(3.0, impact / 2))
                    gone, last = 0.0, now
                elif speed > (0.6 if kind == 'spaz' else 1.2):
                    fast = speed > 4.5
                    if gone >= (1.1 if fast else 0.6) and now - last >= 0.18:
                        sim.drop(gx, gz, SMALL_WAVE if fast else STEP_WAVE)
                        gone, last = 0.0, now
                travel[node] = (gone, last)
            if kind == 'spaz':
                if sub > 0.0:
                    fx, fy, fz = -6 * vx, 18 * sub - 4 * vy, -6 * vz
                    mag = math.sqrt(fx * fx + fy * fy + fz * fz)
                    if mag > 0.1:
                        node.handlemessage('impulse', x, y, z, 0, 0, 0,
                                           mag * sub, 0, 0, 0, fx, fy, fz)
            elif sub > 0.0:
                node.gravity_scale = 1.0 - 1.7 * sub
                k = max(0.0, 1.0 - 3.0 * sub * dt)
                node.velocity = (vx * k, vy * k, vz * k)
            elif self.seen.get(node) is not None:
                node.gravity_scale = 1.0
        self.seen, self.blasts = seen, blasts
        self.fall, self.travel = fall, travel

    def tick(self) -> None:
        if _has_clients():
            self.stop()
            babase.screenmessage('Water off: other players joined.')
            return
        started = time.perf_counter()
        self.frame += 1
        if self.frame % 2 == 0:
            self.cooldown -= 2.0 / FPS
            self._bodies(2.0 / FPS)
        for x, z, kind in self.sim.pending:
            self._launch(x, z, kind)
        self.sim.pending.clear()
        self._blend()
        spent = time.perf_counter() - started
        self.cost += (spent - self.cost) * (0.1 if self.cost else 1.0)


def _mode() -> str:
    return babase.app.config.get('water_mode', 'ripple')


def mode(name: str) -> None:
    if name not in ('ripple', 'sim'):
        babase.screenmessage("Use water.mode('ripple') or water.mode('sim').")
        return
    act, water = _current()
    if water is not None:
        toggle()
    babase.app.config['water_mode'] = name
    babase.app.config.commit()
    if water is not None:
        toggle()
    babase.screenmessage(f'Water mode: {name}.')


def _start(activity: bs.Activity, depth: float = DEPTH) -> None:
    if _has_clients():
        babase.screenmessage('Water is local play only.')
        return
    bake()
    with activity.context:
        kind = Water if _mode() == 'sim' else RippleWater
        activity.customdata['water'] = kind(activity, depth)


def _current() -> tuple[bs.Activity | None, Water | None]:
    act = bs.get_foreground_host_activity()
    return act, act.customdata.get('water') if act else None


def toggle() -> None:
    act, water = _current()
    if act is None:
        return
    if water is None:
        _start(act)
    else:
        with act.context:
            water.stop()
        del act.customdata['water']


def level(depth: float) -> None:
    if _current()[1] is not None:
        toggle()
    act = _current()[0]
    if act is not None:
        _start(act, depth)


def splash() -> None:
    water = _current()[1]
    if water is not None:
        water.sim.crater(water.n / 2, water.n / 2, 0.35,
                         2.2 * water.n / 16)


def _set_res(n: int) -> None:
    global N, TILE
    N = max(4, min(96, int(n)))
    TILE = SIZE / N


def res(n: int) -> None:
    act, water = _current()
    if water is not None:
        toggle()
    _set_res(n)
    babase.app.config['water_res'] = N
    babase.app.config.commit()
    if water is not None:
        toggle()
    babase.screenmessage(
        f'Water: {N}x{N} = {N * N} squares, {TILE:.2f} wide.')


def load() -> None:
    water = _current()[1]
    if water is None:
        babase.screenmessage('Water is not running.')
        return
    ms = water.cost * 1000
    babase.screenmessage(
        f'Water {water.n}x{water.n}: {ms:.1f} ms of '
        f'{1000 / water.hz:.0f} ms per update.')


def _bob(quads: list) -> bytes:
    verts, idx = bytearray(), []
    for n, quad in enumerate(quads):
        for (x, y, z), (u, v) in zip(quad, ((0, 0), (0, 1), (1, 1), (1, 0))):
            verts += struct.pack('<3f2H3h2x', x, y, z, u * 65535, v * 65535,
                                 0, 32767, 0)
        b = n * 4
        idx += [b, b + 1, b + 2, b, b + 2, b + 3]
    return (struct.pack('<4I', 45623, 1, len(quads) * 4, len(quads) * 2)
            + bytes(verts) + struct.pack(f'<{len(idx)}H', *idx))


def _flat(x0: float, z0: float, x1: float, z1: float, y: float) -> list:
    return [(x0, y, z0), (x0, y, z1), (x1, y, z1), (x1, y, z0)]


def _void() -> list:
    r = 60.0
    c = [(x, y, z) for x in (-r, r) for y in (-r, r) for z in (-r, r)]
    faces = ((0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1),
             (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3))
    quads = []
    for f in faces:
        quads.append([c[i] for i in f])
        quads.append([c[i] for i in reversed(f)])
    return quads


def _solid_textures(name: str, color, w: int = 64, h: int = 64,
                    sized: bool = False) -> None:
    mips = max(w, h).bit_length()
    ktx = bytearray(b'\xabKTX 11\xbb\r\n\x1a\n')
    ktx += struct.pack('<13I', 0x04030201, 0, 1, 0, 0x8D64, 0x1907,
                       w, h, 0, 0, 1, mips, 0)
    dds = bytearray(b'DDS ')
    dds += struct.pack('<7I44x', 124, 0x1 | 0x2 | 0x4 | 0x1000 | 0x20000,
                       h, w, w * h // 2, 0, mips)
    dds += struct.pack('<2I4s5I', 32, 4, b'DXT1', 0, 0, 0, 0, 0)
    dds += struct.pack('<5I', 0x401008, 0, 0, 0, 0)
    for level in range(mips):
        bx = max(1, (w >> level) // 4)
        by = max(1, (h >> level) // 4)
        etc, dxt = bytearray(), bytearray()
        for y in range(by):
            for x in range(bx):
                at = ((x + 0.5) / bx, (y + 0.5) / by)
                r, g, b = color(*at, bx) if sized else color(*at)
                low = 0xFF if max(r, g, b) < 8 else 0
                etc += bytes((r & 0xF8, g & 0xF8, b & 0xF8, 2,
                              low, low, low, low))
                c565 = (r >> 3) << 11 | (g >> 2) << 5 | b >> 3
                dxt += struct.pack('<2HI', c565, c565, 0)
        ktx += struct.pack('<I', len(etc)) + etc
        dds += dxt
    _write(f'textures/{name}.ktx', bytes(ktx))
    _write(f'textures/{name}.dds', bytes(dds))


def _preview(u: float, v: float) -> tuple[int, int, int]:
    x, z = (u - 0.5) / 0.34, (v - 0.5) / 0.36
    edge = max(abs(x), abs(z))
    if edge > 1.0:
        return (0, 0, 0)
    r = math.hypot(x * 1.5, z)
    wave = math.sin(r * 17.0) * math.exp(-r * 0.9)
    wave += 0.25 * math.sin(x * 9 + z * 5) * math.sin(z * 11 - x * 4)
    glint = max(0.0, wave - 0.45) * 220
    return tuple(int(max(0, min(255, c + wave * k + glint)))
                 for c, k in ((16, 24), (90, 55), (160, 65)))


def _pool_floor() -> None:
    half, part = SIZE / 2, SIZE / 3
    _write('meshes/water_pool.bob', _bob([
        _flat(i * part - half, j * part - half,
              (i + 1) * part - half, (j + 1) * part - half, 0.02)
        for i in range(3) for j in range(3)]))
    gray = zlib.decompress(base64.b64decode(POOL_TILES))
    levels = {}
    size, data = 128, list(gray)
    while size:
        levels[size] = data
        half_size = size // 2
        data = [(data[y * size + x] + data[y * size + x + 1]
                 + data[(y + 1) * size + x] + data[(y + 1) * size + x + 1]) // 4
                for y in range(0, half_size * 2, 2)
                for x in range(0, half_size * 2, 2)]
        size = half_size

    def color(u: float, v: float, side: int) -> tuple[int, int, int]:
        g = levels[side][int(v * side) * side + int(u * side)]
        return int(g * 0.74), int(g * 0.94), g

    _solid_textures('water_tiles', color, 512, 512, sized=True)


def bake_map() -> None:
    bake()
    floor = _flat(-HALF_X, -HALF_Z, HALF_X, HALF_Z, 0.0)
    _write('meshes/water_floor.bob', _bob([floor]))
    _write('meshes/water_void.bob', _bob(_void()))
    cob = struct.pack('<3I', 13467, 4, 2)
    cob += b''.join(struct.pack('<3f', *p) for p in floor)
    cob += struct.pack('<6I', 0, 1, 2, 0, 2, 3)
    _write('meshes/water_floor.cob', cob)
    _solid_textures('water_black', lambda u, v: (0, 0, 0))
    _pool_floor()
    _solid_textures('water_preview2', _preview, 512, 256)


def _box(x, y, z, sx, sy, sz):
    return (x, y, z, 0.0, 0.0, 0.0, sx, sy, sz)


def _defs() -> SimpleNamespace:
    points: dict = {
        'spawn1': (-7.0, 0.05, 0.0, 0.5, 1.0, 2.5),
        'spawn2': (7.0, 0.05, 0.0, 0.5, 1.0, 2.5),
        'flag1': (-8.0, 0.05, 0.0),
        'flag2': (8.0, 0.05, 0.0),
        'flag_default': (0.0, 0.05, 0.0),
    }
    spots = [(-7, -4), (7, 4), (7, -4), (-7, 4), (0, -6.3), (0, 6.3)]
    for i, (x, z) in enumerate(spots, 1):
        points[f'ffa_spawn{i}'] = (x, 0.05, z, 0.8, 1.0, 0.5)
    boxes = {
        'area_of_interest_bounds': _box(0, 1, 0, 17, 5, 13),
        'map_bounds': _box(0, 5, 0, 30, 22, 26),
    }
    return SimpleNamespace(points=points, boxes=boxes)


class WaterMap(bs.Map):

    name = 'Water'
    defs = _defs()

    @override
    @classmethod
    def get_play_types(cls) -> list[str]:
        return ['water']

    @override
    @classmethod
    def get_preview_texture_name(cls) -> str:
        return 'water_preview2'

    @override
    @classmethod
    def on_preload(cls) -> Any:
        bake_map()
        return {
            'floor': bs.getmesh('water_floor'),
            'solid': bs.getcollisionmesh('water_floor'),
            'void': bs.getmesh('water_void'),
            'black': bs.gettexture('water_black'),
            'pool': bs.getmesh('water_pool'),
            'tiles': bs.gettexture('water_tiles'),
        }

    def __init__(self) -> None:
        super().__init__()
        data = self.preloaddata
        shared = SharedObjects.get()
        self.node = bs.newnode('terrain', delegate=self, attrs={
            'mesh': data['floor'], 'color_texture': data['black'],
            'collision_mesh': data['solid'], 'lighting': False,
            'materials': [shared.footing_material]})
        self.pool = bs.newnode('terrain', attrs={
            'mesh': data['pool'], 'color_texture': data['tiles'],
            'lighting': True, 'affect_bg_dynamics': False})
        self.void = bs.newnode('terrain', attrs={
            'mesh': data['void'], 'color_texture': data['black'],
            'lighting': False, 'background': True})
        gnode = bs.getactivity().globalsnode
        gnode.tint = (1.0, 1.05, 1.15)
        gnode.ambient_color = (1.0, 1.05, 1.15)
        gnode.vignette_outer = (0.7, 0.7, 0.75)
        gnode.vignette_inner = (0.95, 0.95, 0.98)

    @override
    def is_point_near_edge(self, point, running: bool = False) -> bool:
        margin = 1.5 if running else 0.8
        return (abs(point.x) > HALF_X - margin
                or abs(point.z) > HALF_Z - margin)


def _register() -> None:
    classic = babase.app.classic
    if classic is not None and WaterMap.name not in classic.maps:
        bake_map()
        bs.register_map(WaterMap)


class Player(bs.Player['Team']):
    pass


class Team(bs.Team[Player]):
    pass


# ba_meta export bascenev1.GameActivity
class WaterGame(bs.TeamGameActivity[Player, Team]):

    name = 'Water'
    description = 'water everything water'

    @override
    @classmethod
    def get_available_settings(cls, sessiontype):
        return []

    @override
    @classmethod
    def supports_session_type(cls, sessiontype) -> bool:
        return issubclass(sessiontype,
                          (bs.DualTeamSession, bs.FreeForAllSession))

    @override
    @classmethod
    def get_supported_maps(cls, sessiontype) -> list[str]:
        _register()
        return ['Water']

    def __init__(self, settings: dict):
        super().__init__(settings)
        self.default_music = bs.MusicType.GRAND_ROMP

    @override
    def on_begin(self) -> None:
        super().on_begin()
        _start(self)

    @override
    def handlemessage(self, msg: Any) -> Any:
        if isinstance(msg, bs.PlayerDiedMessage):
            super().handlemessage(msg)
            self.respawn_player(msg.getplayer(Player))
            return None
        return super().handlemessage(msg)

    @override
    def end_game(self) -> None:
        self.end(results=bs.GameResults())


# ba_meta export babase.Plugin
class WaterPlugin(babase.Plugin):
    def on_app_running(self) -> None:
        _set_res(babase.app.config.get('water_res', N))
        _register()
        original = bs.GameActivity.on_begin

        def on_begin(activity: bs.GameActivity) -> None:
            original(activity)
            if AUTO and not isinstance(activity, WaterGame):
                try:
                    _start(activity)
                except Exception:
                    babase.print_exception('water: start failed')

        bs.GameActivity.on_begin = on_begin


_register()
