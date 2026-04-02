"""
Industry utility — Mapping industry_code → name and other metadata.
Used throughout the app for auto-fill and display.
"""

# Danh sách ngành nghề theo VSIC (Vietnam Standard Industrial Classification)
# Kết hợp với Thông tư 40/2021/TT-BTC để hiển thị tên ngành cho user chọn
INDUSTRY_MAP: dict[str, str] = {
    "01": "Nông, lâm nghiệp",
    "02": "Lâm nghiệp",
    "03": "Khai thác thủy sản",
    "10": "Sản xuất, chế biến thực phẩm",
    "13": "Dệt may",
    "16": "Chế biến gỗ, lâm sản",
    "20": "Sản xuất hóa chất",
    "25": "Sản xuất kim loại",
    "41": "Xây dựng nhà ở",
    "43": "Lắp đặt, sửa chữa",
    "45": "Mua bán, sửa chữa xe cơ giới",
    "46": "Bán buôn hàng hóa",
    "47": "Bán lẻ hàng hóa",
    "49": "Vận tải đường bộ",
    "52": "Kho bãi, hỗ trợ vận tải",
    "55": "Dịch vụ lưu trú (khách sạn, nhà nghỉ)",
    "56": "Dịch vụ ăn uống (nhà hàng, quán ăn)",
    "58": "Xuất bản, in ấn",
    "62": "Lập trình, công nghệ thông tin",
    "63": "Dịch vụ thông tin",
    "68": "Kinh doanh bất động sản",
    "69": "Luật, tư vấn, kế toán",
    "70": "Tư vấn quản lý, kinh doanh",
    "71": "Kiến trúc, kỹ thuật",
    "73": "Quảng cáo, nghiên cứu thị trường",
    "74": "Thiết kế, nhiếp ảnh",
    "75": "Dịch vụ thú y",
    "77": "Cho thuê tài sản",
    "80": "Dịch vụ bảo vệ",
    "81": "Vệ sinh, cảnh quan",
    "82": "Hỗ trợ văn phòng",
    "85": "Giáo dục, đào tạo",
    "86": "Y tế, dịch vụ chăm sóc sức khỏe",
    "87": "Điều dưỡng, phục hồi chức năng",
    "90": "Nghệ thuật, biểu diễn",
    "93": "Thể thao, vui chơi giải trí",
    "95": "Sửa chữa máy tính, đồ dùng",
    "96": "Làm đẹp, spa, nail, massage",
    "99": "Hoạt động kinh doanh khác",
}


def get_industry_name(code: str) -> str:
    """Trả tên ngành theo code, fallback về 'Hoạt động kinh doanh khác'."""
    return INDUSTRY_MAP.get(code, "Hoạt động kinh doanh khác")


# Nhóm thuế theo TT40/2021/TT-BTC (để seed TaxRules)
# Tuple: (industry_code, vat_rate, pit_rate)
# Nhóm 1: Phân phối, cung cấp hàng hóa  → VAT 1%, TNCN 0.5%
# Nhóm 2: Sản xuất, vận tải, có gắn HH  → VAT 3%, TNCN 1.5%
# Nhóm 3: Dịch vụ, xây dựng không bao thầu NVL → VAT 5%, TNCN 2%
# Nhóm 4: Dịch vụ ăn uống               → VAT 3%, TNCN 1.5%
# Nhóm 5: Hoạt động khác                → VAT 2%, TNCN 1%
TAX_GROUPS = {
    "group1_trading":      ("01", "02", "03", "46", "47", "52", "58", "68", "77", "80", "81"),
    "group2_production":   ("10", "13", "16", "20", "25", "41", "43", "45", "49"),
    "group3_service":      ("62", "63", "69", "70", "71", "73", "74", "75", "82", "85", "86", "87", "90", "93", "95"),
    "group4_food":         ("55", "56",),
    "group5_other":        ("99",),
    "group6_beauty":       ("96",),
}
