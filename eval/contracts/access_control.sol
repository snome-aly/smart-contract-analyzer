// SPDX-License-Identifier: MIT
pragma solidity ^0.8.0;

/// @notice 缺少访问控制：任何人可调用 drain() 转走合约资金
/// eval 预期发现：[HIGH] missing access control (SWC-105)
contract AccessControlMissing {
    address public owner;
    mapping(address => uint256) public deposits;

    constructor() {
        owner = msg.sender;
    }

    function deposit() external payable {
        deposits[msg.sender] += msg.value;
    }

    // 漏洞：没有 require(msg.sender == owner) 检查
    function drain(address payable to) external {
        to.transfer(address(this).balance);
    }

    function withdraw() external {
        uint256 amount = deposits[msg.sender];
        require(amount > 0, "nothing to withdraw");
        deposits[msg.sender] = 0;
        (bool ok, ) = msg.sender.call{value: amount}("");
        require(ok, "failed");
    }
}
