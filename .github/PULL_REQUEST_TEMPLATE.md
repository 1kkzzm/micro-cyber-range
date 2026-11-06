## Mô tả
<!-- Thay đổi gì, vì sao. Link issue: Closes #… -->

## Thuộc Step / Role
- Step: <!-- 1..10 theo spec -->
- Role: <!-- A-network / B-routing-lab / C-access-realtime / D-security-scoring -->

## Kiểm thử
- [ ] `make lint` sạch
- [ ] `make test` pass (thêm test cho code mới)
- [ ] Đã chạy thủ công: <!-- mô tả / ảnh chụp / log -->
- [ ] Nếu đổi API: đã chạy `make openapi` và `npm run gen:api`
- [ ] Nếu đổi DB: đã tạo migration (`make migration m="..."`)
- [ ] Nếu đổi topology DSL: đã cập nhật `docs/05-topology-dsl.md`

## Tự kiểm (quy định học thuật)
- [ ] Tôi hiểu và giải thích được 100% code trong PR này
- [ ] Code tham khảo từ nguồn ngoài đã được ghi credit trong comment
