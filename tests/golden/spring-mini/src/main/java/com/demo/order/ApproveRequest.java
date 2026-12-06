package com.demo.order;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;

public class ApproveRequest {

    @NotBlank
    private String orderId;

    @Size(max = 200)
    private String remark;
}
