// SPDX-License-Identifier: MIT
pragma solidity ^0.8.0;

/**
 * @title VulnerableVault
 * @notice 故意植入多种经典漏洞的测试合约，供 Day 2+ 工具扫描使用。
 *
 * 已植入漏洞清单（供学习参考）：
 *  1. [HIGH]   重入攻击 (Reentrancy)         — withdraw() 先转账后清零
 *  2. [HIGH]   缺少访问控制 (Missing Access)  — emergencyDrain() 无 owner 检查
 *  3. [MEDIUM] 整数上溢风险 (Overflow risk)   — 旧式 uint 算术（注释演示）
 *  4. [LOW]    Gas 浪费：循环中读 storage     — getTopDepositors() 循环
 *  5. [LOW]    未检查返回值 (Unchecked call)  — lowLevelSend()
 *  6. [INFO]   不必要的公开变量暴露            — balances 设为 public
 */
contract VulnerableVault {

    // ── 状态变量 ────────────────────────────────────────────────────────────
    address public owner;
    mapping(address => uint256) public balances;   // [INFO] public 暴露余额
    address[] public depositors;

    // ── 事件 ────────────────────────────────────────────────────────────────
    event Deposit(address indexed user, uint256 amount);
    event Withdraw(address indexed user, uint256 amount);
    event Drain(address indexed to, uint256 amount);

    // ── 构造函数 ─────────────────────────────────────────────────────────────
    constructor() {
        owner = msg.sender;
    }

    // ── 存款 ─────────────────────────────────────────────────────────────────
    function deposit() external payable {
        require(msg.value > 0, "must send ETH");
        if (balances[msg.sender] == 0) {
            depositors.push(msg.sender);
        }
        balances[msg.sender] += msg.value;
        emit Deposit(msg.sender, msg.value);
    }

    // ── [HIGH] 重入漏洞：先 call 转账，再清零余额 ─────────────────────────────
    // 攻击者合约可以在 receive() 中再次调用 withdraw()
    function withdraw(uint256 amount) external {
        require(balances[msg.sender] >= amount, "insufficient balance");

        // 🚨 漏洞：先转账
        (bool success, ) = msg.sender.call{value: amount}("");
        require(success, "transfer failed");

        // 🚨 漏洞：后清零（攻击者可在转账时重入，余额还未清零）
        balances[msg.sender] -= amount;

        emit Withdraw(msg.sender, amount);
    }

    // ── [HIGH] 缺少访问控制：任何人都可以清空合约 ────────────────────────────
    // 正确做法：require(msg.sender == owner, "not owner");
    function emergencyDrain(address payable to) external {
        // 🚨 漏洞：没有 onlyOwner 修饰符
        uint256 bal = address(this).balance;
        to.transfer(bal);
        emit Drain(to, bal);
    }

    // ── [LOW] Gas 浪费：循环中每次都读 storage 数组长度 ─────────────────────
    // 正确做法：uint256 len = depositors.length; for (uint i = 0; i < len; i++)
    function getTopDepositors(uint256 n) external view returns (address[] memory) {
        uint256 count = n < depositors.length ? n : depositors.length;
        address[] memory result = new address[](count);
        for (uint256 i = 0; i < count; i++) {
            // 🚨 Gas: depositors[i] 每次都读 storage
            result[i] = depositors[i];
        }
        return result;
    }

    // ── [LOW] 未检查底层调用返回值 ────────────────────────────────────────────
    function lowLevelSend(address payable to, uint256 amount) external {
        require(msg.sender == owner, "not owner");
        // 🚨 漏洞：send() 失败时只返回 false，未 require(success)
        to.send(amount);
    }

    // ── [MEDIUM] 演示：旧版整数溢出（pragma < 0.8 才会真正溢出，此处仅供工具检测）
    function unsafeAdd(uint256 a, uint256 b) external pure returns (uint256) {
        // 0.8+ 会自动 revert，但 Mythril 仍会标记此类模式
        return a + b;
    }

    // ── 查询余额 ──────────────────────────────────────────────────────────────
    function getBalance() external view returns (uint256) {
        return balances[msg.sender];
    }

    function test() external view returns (uint256) {}



    // ── 接收 ETH ──────────────────────────────────────────────────────────────
    receive() external payable {
        balances[msg.sender] += msg.value;
    }
}
